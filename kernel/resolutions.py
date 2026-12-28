"""How the merge of kernel/pins.json is settled, hunk by hunk. Read by tools/kernel_merge.py.

R[path] is a list with one entry for each conflict in the file, in order:
  'ours'   the device tree's lines      'lts'    upstream's lines
  'both'   ours, then lts's             'bothr'  lts's, then ours
  text     these lines instead
R[path] can also be 'ours' or 'lts' (the whole file of that side) or 'delete'.
E[path] is a list of (before, after): `before` must be in the resolved file exactly once, or as often as a
third value says.
U lists files that are taken from upstream although git saw no conflict.

The device tree is the one of the exynos1480 organisation: Google's android14-6.1 with a small import of
Samsung's source. Upstream wins a conflict, and Samsung's lines stay where the phone needs them.
"""
R = {}
E = {}
U = []

# --- f2fs ---
R['fs/f2fs/file.c'] = ['''
		if (sbi->pin_guaranteed_blkaddr) {
			unsigned int secno, last_secno;

			last_secno = GET_SECNO(sbi, sbi->pin_guaranteed_blkaddr - 1);

			spin_lock(&FREE_I(sbi)->segmap_lock);
			secno = find_next_zero_bit(FREE_I(sbi)->free_secmap,
						 MAIN_SECS(sbi), 0);
			if (secno > last_secno) {
				spin_unlock(&FREE_I(sbi)->segmap_lock);
				err = f2fs_gc_for_pinned_type(sbi);
				if (err) {
					f2fs_up_write(&sbi->pin_sem);
					goto out_err;
				}
			} else {
				sbi->pin_reserved_sec = secno;
				spin_unlock(&FREE_I(sbi)->segmap_lock);
			}
		}

		err = f2fs_allocate_pinning_section(sbi);
		if (err) {
			f2fs_up_write(&sbi->pin_sem);
			goto out_err;
		}
''']
# The merge that brought android14-6.1 into the device tree doubled these two lines: the second one unlocks
# a lock that nothing holds.
E['fs/f2fs/file.c'] = [
    ('\n\t\tf2fs_allocate_new_section(sbi, CURSEG_COLD_DATA_PINNED, false);\n\t\tf2fs_unlock_op(sbi, &lc);\n', ''),
]
# Upstream moved the extent trees behind these checks. Samsung's dumps stay with each check.
R['fs/f2fs/inode.c'] = ['''
	if (!sanity_check_extent_cache(inode, node_page)) {
		print_block_data(sbi->sb, inode->i_ino, page_address(node_page),
				0, F2FS_BLKSIZE);
		f2fs_bug_on(sbi, 1);
''', 'both']
# Upstream drops the dirty flag of a bad node page instead of its uptodate flag.
R['fs/f2fs/node.c'] = ['''
	if (PageUptodate(page)) {
		print_block_data(sbi->sb, nid, page_address(page), 0, F2FS_BLKSIZE);
		if (!is_zeroed_page(page, 0, F2FS_BLKSIZE))
			f2fs_print_lower_node(sbi, page);
		f2fs_bug_on(sbi, 1);
	}
	clear_node_page_dirty(page);
''']
R['fs/f2fs/gc.c'] = [
    'lts',   # upstream's new f2fs_gc_range() and the header of free_segment_range()
    'ours',  # the free sections of the range are counted further up; upstream's copy would subtract them twice
    'lts',   # f2fs_allocate_segment_for_resize() can fail now
    'lts',   # the loop is f2fs_gc_range() now
    'lts',   # upstream's lock around the free section count
    'lts',   # a failed range does not ask for fsck any more (upstream's label recover_user_blocks)
    'lts',
]
# Left by an earlier merge in the device tree: a second declaration, and a loop over a variable it does not have.
E['fs/f2fs/gc.c'] = [
    ('\tunsigned int freed_secs = 0;\n\tint gc_mode, gc_type;\n\tunsigned int freed_secs = 0;\n',
     '\tunsigned int freed_secs = 0;\n\tint gc_mode, gc_type;\n'),
    ('\tfor (segno = MAIN_SECS(sbi); segno <= end_secno; segno++) {\n'
     '\t\tif (!test_bit(segno, FREE_I(sbi)->free_secmap))\n',
     '\tfor (secno = MAIN_SECS(sbi); secno <= end_secno; secno++) {\n'
     '\t\tif (!test_bit(secno, FREE_I(sbi)->free_secmap))\n'),
    # upstream's error code; `err` is 0 here, so a read-only file system would report that it was resized
    ('\tif (f2fs_readonly(sbi->sb)) {\n\t\tthaw_super(sbi->sb);\n\t\treturn err;\n',
     '\tif (f2fs_readonly(sbi->sb)) {\n\t\tthaw_super(sbi->sb);\n\t\treturn -EROFS;\n'),
]
# Two limits for pinned files meet here: Samsung's guaranteed area (pin_guaranteed_blkaddr) and upstream's
# pinned_area_max_secno. Both stay, and Samsung's fallback to more sections ends at upstream's limit.
R['fs/f2fs/segment.c'] = [
    '''
	secno = find_next_zero_bit(free_i->free_secmap, total_secs, hint);
	if (secno >= total_secs) {
		secno = find_first_zero_bit(free_i->free_secmap,
							total_secs);
		if (unlikely(secno >= total_secs)) {
			if (sec_alloc_pin) {
				static bool sec_ddp_log_nofree;

				total_secs = max_secno;
				total_zones = total_secs / sbi->secs_per_zone;
				secno = find_first_zero_bit(free_i->free_secmap,
							total_secs);
				if (!sec_ddp_log_nofree) {
					ST_LOG("[DDP] no free space in the non-shrinkable area, secno: %u", secno);
					sec_ddp_log_nofree = true;
				}
				if (unlikely(secno >= total_secs)) {
					ret = has_unpinned_area(sbi) ? -EAGAIN : -ENOSPC;
					need_bug_on = !has_unpinned_area(sbi);
					goto out_unlock;
				}
			} else {
				ret = (pinning && has_unpinned_area(sbi)) ?
						-EAGAIN : -ENOSPC;
				need_bug_on = !pinning;
				goto out_unlock;
			}
''',
    'ours',  # Samsung returns an error here instead of a BUG
    '''
	if (need_bug_on)
		f2fs_bug_on(sbi, 1);
''',
    'lts',  # get_new_segment() tells a pinned allocation from the others itself
    'lts',
    'both',
    '''
	    !get_ckpt_valid_blocks(sbi, curseg->segno, new_sec)) {
		if (type == CURSEG_COLD_DATA_PINNED && sbi->pin_guaranteed_blkaddr) {
			if (curseg->segno >= GET_SEGNO(sbi, sbi->pin_guaranteed_blkaddr))
				goto allocate;
			sbi->pin_reserved_sec = NULL_SECNO;
		}
		return 0;
	}

allocate:
''',
    'lts',
    'lts',
]
E['fs/f2fs/segment.c'] = [
    ('\t\tmax_secno = min(sbi->pinned_area_max_secno, MAIN_SECS(sbi));\n\t\thint = 0;\n',
     '\t\tmax_secno = min(sbi->pinned_area_max_secno, MAIN_SECS(sbi));\n'
     '\t\ttotal_secs = min(total_secs, max_secno);\n\t\thint = 0;\n'),
    # change_curseg() returns an int upstream now. Samsung's shutdown workaround after the check of sum_page can
    # never run (that check returns on the same error) and has a bare return.
    ('\t/* W/A - prevent panic while shutdown */\n\tif (unlikely(ignore_fs_panic && IS_ERR(sum_page))) {\n'
     '\t\t//pr_err("%s: Ignore panic err=%ld\\n", __func__, PTR_ERR(sum_page));\n\t\treturn;\n\t}\n\n', ''),
]
R['fs/f2fs/sysfs.c'] = ['both']  # both feature attributes
R['fs/f2fs/f2fs.h'] = ['both']  # the device tree's statistics types, then the gc thread struct that upstream moved here
# 6.1.193 stopped setting this mark (e28c109055ce), since f2fs had no reader left for it. Android's kernels have one in
# mm/filemap.c: the file cache that uses the camera's reserved memory (400 MiB) while the camera is closed. Without the
# mark, no file of /data gets into it. The fault that was repaired there was a shortcut in f2fs_vm_page_mkwrite(), and
# that stays out.
E['fs/f2fs/data.c'] = [
    ('\t\tblock_nr = map->m_pblk + block_in_file - map->m_lblk;\n\n'
     '\t\tif (!PageUptodate(page) && (!PageSwapCache(page) &&',
     '\t\tblock_nr = map->m_pblk + block_in_file - map->m_lblk;\n\t\tSetPageMappedToDisk(page);\n\n'
     '\t\tif (!PageUptodate(page) && (!PageSwapCache(page) &&'),
]

# --- Other core code ---
# Samsung limits a block request to 1 MiB in three places. The device tree has only the first one, so a request whose
# pages lie next to each other in memory could still grow past it.
E['block/bio.c'] = [
    ('\t\t\tif (bio->bi_iter.bi_size > UINT_MAX - len) {', '\t\t\tif (bio->bi_iter.bi_size > BIO_MAX_BYTES - len) {'),
    ('\tsize = iov_iter_get_pages2(iter, pages, UINT_MAX - bio->bi_iter.bi_size,',
     '\tsize = iov_iter_get_pages2(iter, pages, BIO_MAX_BYTES - bio->bi_iter.bi_size,'),
]
R['fs/Kconfig'] = ['source "fs/sdfat/Kconfig"\n']  # upstream removed the old NTFS driver
R['fs/quota/dquot.c'] = ['lts']  # upstream's own workqueue for the same fix
R['include/linux/fs.h'] = ['both']  # two different superblock flags
R['kernel/irq/manage.c'] = ['both']
R['mm/mmap.c'] = ['both']
R['mm/page_alloc.c'] = ['both']  # the log of a long stall, then upstream's recheck of the zones
# The list of processes is also printed during a panic, when a stopped CPU may hold the lock of a task for good.
# Samsung's newest source skips such a task instead of waiting for it.
E['mm/sec_mm/dump_tasks.c'] = [('\t\ttask_lock(t);\n', '\t\tif (!spin_trylock(&t->alloc_lock))\n\t\t\tcontinue;\n')]
# Upstream takes the lock with guard() and has no unlock left in this function: the other side would never unlock.
R['sound/core/info.c'] = ['lts']
R['android/abi_gki_aarch64.stg.allowed_breaks'] = 'lts'

# --- Modules on this phone, so the stock ones are loaded and these are not built into the Image ---
for _path in ('drivers/pwm/pwm-samsung.c', 'drivers/ufs/host/ufs-exynos.c', 'drivers/ufs/host/ufs-exynos.h'):
    R[_path] = 'ours'

# Upstream's layout, with Samsung's counter of corrected blocks kept inside braces.
R['drivers/md/dm-verity-target.c'] = ['''
		} else if (verity_fec_decode(v, io, DM_VERITY_BLOCK_TYPE_METADATA,
					     hash_block, data, NULL) == 0) {
#ifdef SEC_HEX_DEBUG
			add_fec_correct_blks();
			add_fc_blks_entry(hash_block,v->data_dev->name);
#endif
''']

# --- USB and SD card ---
# Upstream stops the DMA here now. Samsung has no fault timer and clears host->data after the completion.
R['drivers/mmc/host/dw_mmc.c'] = ['''
			dw_mci_stop_dma(host);
''']
# Samsung's loop takes several packets per buffer and already checks the length before each header.
R['drivers/usb/gadget/function/rndis.c'] = ['ours']
# Upstream's call, with Samsung's shorter wait for the command ring.
R['drivers/usb/host/xhci-ring.c'] = ['''
	ret = xhci_handshake(&xhci->op_regs->cmd_ring,
#if defined(CONFIG_USB_HOST_SAMSUNG_FEATURE)
			CMD_RING_RUNNING, 0, 5 * 100 * 1000);
#else
			CMD_RING_RUNNING, 0, 5 * 1000 * 1000);
#endif
''']
R['include/linux/usb/quirks.h'] = ['bothr']

# The device tree still turns the PHY suspend off when it leaves host mode, as Samsung's older source did. Upstream
# keeps it on ("usb: dwc3: keep susphy enabled during exit to avoid controller faults"), and so does Samsung's newest.
R['drivers/usb/dwc3/host.c'] = ['lts']
# Samsung's switch that forbids HID over USB accessory stays, in front of upstream's new locking.
R['drivers/usb/gadget/function/f_accessory.c'] = ['both', '''
	/* Check if HID commands are restricted */
	if (dev->usb_acc_restrict && (b_request == ACCESSORY_REGISTER_HID)) {
		put_acc_dev(dev);
		return -EOPNOTSUPP;
	}

	/*
	 * Serialize AOA ep0 admission, command updates, and cdev->req arming
	 * under cdev->lock -> dev->lock. Do not reject on cdev->setup_pending
	 * alone, because composite_ep0_queue() can leave it stuck true on UDCs
	 * that complete synchronously or skip delayed-status giveback.
	 */
	spin_lock_irqsave(&cdev->lock, flags);
	if (cdev->delayed_status) {
		spin_unlock_irqrestore(&cdev->lock, flags);
		put_acc_dev(dev);
		return -EBUSY;
	}
	spin_lock(&dev->lock);
	if (dev->cleanup) {
		value = -ENODEV;
		goto err_unlock;
	}
	if (dev->ep0_ctx.req) {
		if (dev->ep0_ctx.req == cdev->req &&
		    !acc_ep0_is_data_complete(cdev->req->complete)) {
			dev->ep0_ctx.req = NULL;
			dev->ep0_ctx.op = ACC_EP0_NONE;
		} else {
			value = -EBUSY;
			goto err_unlock;
		}
	}
	/* Also reject if a prior AOA data-stage transfer is still in flight. */
	if (acc_ep0_is_data_complete(cdev->req->complete) &&
	    cdev->req->context == cdev &&
	    cdev->req->status == -EINPROGRESS) {
		value = -EBUSY;
		goto err_unlock;
	}
''']
# After a USB device had been plugged in, Samsung's older source left the network device of USB tethering behind when
# that function went away (host_detect). Its newest source does not, and upstream tests the device itself now.
R['drivers/usb/gadget/function/f_rndis.c'] = ['lts']
E['drivers/usb/gadget/function/f_rndis.c'] = [('extern int host_detect;\n', '')]
E['drivers/usb/dwc3/core.c'] = [
    ('int host_detect;\nEXPORT_SYMBOL_GPL(host_detect);\n\n', ''),
    ('\t\thost_detect = 1;\n', ''),
]

# --- Device mapper ---
# Upstream moved the block device into struct dm_dev_internal and made the error counter atomic. Samsung's code,
# which git merged without a conflict, still has the old forms.
E['drivers/md/dm-ioctl.c'] = [
    ('rq = bdev_get_queue(dd->dm_dev->bdev);', 'rq = bdev_get_queue(dd->bdev);'),
    ('else if (rq != bdev_get_queue(dd->dm_dev->bdev))', 'else if (rq != bdev_get_queue(dd->bdev))'),
]
E['drivers/md/dm-verity-debug.c'] = [
    ('if (v->corrupted_errs >= DM_VERITY_MAX_CORRUPTED_ERRS)',
     'if (atomic_read(&v->corrupted_errs) >= DM_VERITY_MAX_CORRUPTED_ERRS)'),
    ('v->corrupted_errs++;', 'atomic_inc(&v->corrupted_errs);'),
    ('if (v->corrupted_errs == DM_VERITY_MAX_CORRUPTED_ERRS)',
     'if (atomic_read(&v->corrupted_errs) == DM_VERITY_MAX_CORRUPTED_ERRS)'),
]

# --- What the stock modules and the phone need ---
# The stock xhci-exynos module was built against struct usb_hub without this field (it came after 6.1.93), so
# it goes to the end. No CRC check sees this: the struct is private to the USB core. Found by the Thanatos
# kernel, which panicked at the first OTG connection.
E['drivers/usb/core/hub.h'] = [
    ('\tstruct delayed_work\tpost_resume_work;\n', ''),
    ('\tstruct list_head        onboard_hub_devs;\n};',
     '\tstruct list_head        onboard_hub_devs;\n\tstruct delayed_work\tpost_resume_work;\n};'),
]
# struct usb_udc: upstream put a pointer before `dev`. Samsung's USB driver has a private copy of the old layout
# (dwc3-exynos.h), and module checksums do not cover a structure of core.c. At the end, the old offsets hold.
E['drivers/usb/gadget/udc/core.c'] = [
    ('\tvoid\t\t\t\t(*gadget_release)(struct device *dev);\n', ''),
    ('\tstruct mutex\t\t\tconnect_lock;\n};',
     '\tstruct mutex\t\t\tconnect_lock;\n\tvoid\t\t\t\t(*gadget_release)(struct device *dev);\n};'),
]
# The device tree deleted these lists, which lets any unsigned module stand in for a protected GKI one. They stay;
# the build trusts the certificate of the stock modules instead.
U += ['android/abi_gki_protected_exports_aarch64', 'android/abi_gki_protected_exports_x86_64']
# Google pads the certificate of the kernel's own key to 8 bytes, "in case of short serial number". The reader of the
# list takes the padding for a certificate and stops there, so the stock keys that follow it never get in, and the
# kernel refuses every stock GKI module that exports a protected symbol: rfkill, and with it Bluetooth and Wi-Fi.
# Upstream has no padding.
E['certs/system_certificates.S'] = [('\t.balign 8 /* hack to pad in case of short serial number */\n', '')]
# The import of Samsung's source put these two files back to 6.1.162. The A55 does not build them (DRM_EXYNOS is off).
U += ['drivers/gpu/drm/exynos/exynos_drm_drv.h', 'drivers/gpu/drm/exynos/exynos_drm_vidi.c']

# --- What DeathUI 9 needs ---
# One UI 9 tells the USB driver in words whether the phone is locked. The stock usb_notify_layer module only knows the
# numbers of older systems: it refuses every word (ENOMEM), stays in the state that it starts with, and there no stick,
# mouse or keyboard gets through. First seen in the bug report of an SM-A556B, reported again on an SM-A556E with this
# kernel. A refused word now goes to the driver as its number, so Samsung's block for the lock screen works too.
# Thanatos 1.2.2 has another repair for the same fault: it unlocks USB once at boot, for ROMs that write nothing.
E['drivers/base/core.c'] = [
    ('static ssize_t dev_attr_store(struct kobject *kobj, struct attribute *attr,\n', '''/*
 * One UI 9 reports the screen lock to the USB driver of the Galaxy A55 in words.
 * The stock driver, usb_notify_layer.ko, only reads numbers. It refuses the
 * words and never lets a USB device in. Hand it the number that Samsung's newer
 * version of the driver has for the word.
 */
static ssize_t usb_sl_store_word(struct device *dev,
				 struct device_attribute *attr,
				 const char *buf, size_t count)
{
	static const struct {
		const char *word;
		const char *number;
	} states[] = {
		{ "SUNNY_WORK_MODE", "0" },	/* unlocked */
		{ "CLOUDY_WORK_MODE", "1" },	/* locked, block switched off */
		{ "RAINY_RESTRICT_MODE", "2" },	/* locked, no new device */
		{ "STORMY_RESTRICT_MODE", "2" }, /* the same, but Android Auto */
	};
	ssize_t ret = -ENOMEM;
	int i;

	for (i = 0; i < ARRAY_SIZE(states); i++) {
		if (sysfs_streq(buf, states[i].word)) {
			ret = attr->store(dev, attr, states[i].number, 1);
			break;
		}
	}
	return ret < 0 ? ret : count;
}

static ssize_t dev_attr_store(struct kobject *kobj, struct attribute *attr,
'''),
    ('\t\tret = dev_attr->store(dev, dev_attr, buf, count);\n', '''\t\tret = dev_attr->store(dev, dev_attr, buf, count);
	if (ret == -ENOMEM && !strcmp(attr->name, "usb_sl") &&
	    dev->class && !strcmp(dev->class->name, "usb_notify"))
		ret = usb_sl_store_word(dev, dev_attr, buf, count);
'''),
]

# --- Samsung's drivers that are built as modules ---
# Upstream passes the arguments of the GPU scheduler in a structure now. The same values as before.
E['drivers/gpu/drm/samsung/gpu/sgpu/amdgpu_fence.c'] = [
    ('''		r = drm_sched_init(&ring->sched, &amdgpu_sched_ops,
				   ring->num_hw_submission, amdgpu_job_hang_limit,
				   timeout, NULL, NULL, ring->name, adev->dev);
''', '''		r = drm_sched_init(&ring->sched, &(const struct drm_sched_init_args) {
				.ops = &amdgpu_sched_ops,
				.credit_limit = ring->num_hw_submission,
				.hang_limit = amdgpu_job_hang_limit,
				.timeout = timeout,
				.name = ring->name,
				.dev = adev->dev,
		});
'''),
]
# seqlock.h has an enum value with the name of this lock now.
E['drivers/misc/samsung/scsc/client_test.c'] = [('ss_lock', 'client_test_lock', 5)]
