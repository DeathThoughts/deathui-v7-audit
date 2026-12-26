import pathlib,struct,subprocess,threading,zlib,sys
root=pathlib.Path('d9')
parts=[root/f'super.img.zip.{i:03}' for i in range(1,7)]
p=subprocess.Popen([sys.argv[1] if len(sys.argv)>1 else 'lz4','-dc'],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
errors=[]
def feed():
 try:
  remaining=10556743012; crc=0
  for index,part in enumerate(parts):
   with part.open('rb') as f:
    if index==0:
     h=f.read(30); n,x=struct.unpack_from('<HH',h,26)
     assert h[:4]==b'PK\x03\x04' and struct.unpack_from('<H',h,8)[0]==0
     assert f.read(n)==b'super.img.lz4'; f.read(x)
    while remaining and (data:=f.read(min(4<<20,remaining))):
     crc=zlib.crc32(data,crc); p.stdin.write(data); remaining-=len(data)
    if index==5:
     tail=f.read(); i=tail.index(b'PK\x01\x02')
     assert not remaining and crc==struct.unpack_from('<I',tail,i+16)[0]
   part.unlink()
 except Exception as e:errors.append(e)
 finally:p.stdin.close()
t=threading.Thread(target=feed,daemon=True);t.start()
r=p.stdout
start=2048*512; end=start+15756472*512
try:
 magic,_,_,fh,ch,bs,blocks,count,_=struct.unpack('<I4H4I',r.read(28))
 assert (magic,fh,ch)==(0xed26ff3a,28,12)
 pos=0
 with (root/'system.partial').open('wb') as out, (root/'product.partial').open('wb') as product, (root/'system_ext.partial').open('wb') as system_ext:
  for _ in range(count):
   kind,_,n,total=struct.unpack('<HHII',r.read(12))
   rem=n*bs
   if kind==0xcac4:r.read(4);continue
   assert kind in (0xcac1,0xcac2,0xcac3)
   if kind==0xcac2:fill=r.read(4)
   while rem:
    k=min(rem,4<<20)
    data=r.read(k) if kind==0xcac1 else fill*(k//4) if kind==0xcac2 else None
    a,z=max(start,pos),min(end,pos+k)
    if data is not None:
     assert len(data)==k
     if a<z:out.seek(a-start);out.write(data[a-pos:z-pos])
     pa,pz=max(15761408*512,pos),min((15761408+3271432)*512,pos+k)
     if pa<pz:product.seek(pa-15761408*512);product.write(data[pa-pos:pz-pos])
     ea,ez=max(19058688*512,pos),min((19058688+326144)*512,pos+k)
     if ea<ez:system_ext.seek(ea-19058688*512);system_ext.write(data[ea-pos:ez-pos])
    pos+=k;rem-=k
  out.truncate(end-start); product.truncate(3271432*512); system_ext.truncate(326144*512)
 assert pos==blocks*bs and not r.read(1)
 t.join()
 if errors:raise errors[0]
 assert p.wait()==0
 (root/'system.partial').rename(root/'system.img')
 (root/'product.partial').rename(root/'product.img')
 (root/'system_ext.partial').rename(root/'system_ext.img')
finally:
 if p.poll() is None:p.terminate()
