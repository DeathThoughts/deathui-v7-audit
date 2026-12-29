### AnyKernel3 Ramdisk Mod Script
## osm0sis @ xda-developers
# The kernel of DeathUI 9 for the Galaxy A55. It replaces only the Image in the boot partition: the header of the
# stock boot image stays, the ramdisk is in init_boot and vbmeta is not touched.

### AnyKernel setup
# global properties
properties() { '
kernel.string=Death’s Kernel-V2.0 for the Galaxy A55 (SM-A556B, SM-A556E), @MANAGER@
do.devicecheck=1
do.modules=0
do.systemless=0
do.cleanup=1
do.cleanuponabort=0
device.name1=a55x
device.name2=
device.name3=
device.name4=
device.name5=
supported.versions=
supported.patchlevels=
supported.vendorpatchlevels=
'; } # end properties

# boot shell variables
BLOCK=boot;
IS_SLOT_DEVICE=1;
RAMDISK_COMPRESSION=auto;
PATCH_VBMETA_FLAG=0;

# import functions/variables and setup patching - see for reference (DO NOT REMOVE)
. tools/ak3-core.sh;

# boot install
split_boot; # there is no ramdisk in boot
flash_boot;
## end boot install
