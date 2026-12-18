"""Build the v2 portable/installer and a small bridge for the v1 updater."""
from hashlib import sha256
import json
from pathlib import Path
from shutil import copy2
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parents[1]
out = root / 'dist'
version = (root/'VERSION').read_text().strip()
folder = out / f'Yaogan-Lighting-v{version}'
folder.mkdir(exist_ok=True)
payload = [out / (name + '.exe') for name in
           ('Yaogan-Lighting','YaoganCtl','G610-Lighting','MADE90-Lighting','made90ctl')]
payload += [root / f for f in ('LICENSE','README.md','THIRD_PARTY_NOTICES.md','Studio.txt','AI-API.md')]
payload += [root/'packaging'/name for name in ('Update.ps1','Install.ps1','Install-or-Update.cmd','Stop.cmd')]
payload += [p for p in (root/'third-party').rglob('*') if p.is_file()]
manifest = dict(version=version,files={})
archive = out / f'Yaogan-Lighting-Studio-v{version}-Windows-x64.zip'
with ZipFile(archive,'w',ZIP_DEFLATED,compresslevel=5) as z:
    for src in payload:
        name = src.relative_to(root).as_posix() if 'third-party' in src.parts else src.name
        target = folder/name
        target.parent.mkdir(exist_ok=True,parents=True)
        copy2(src,target)
        manifest['files'][name] = sha256(target.read_bytes()).hexdigest()
        z.write(target,name)
    (folder/'manifest.json').write_text(json.dumps(manifest,indent=2))
    z.write(folder/'manifest.json','manifest.json')
# v1 clients look up this exact name and call Install.ps1 at archive root.
bridge = out / f'MADE90-Lighting-Studio-v{version}-Windows-x64.zip'
with ZipFile(bridge,'w',ZIP_DEFLATED) as z:
    z.write(root/'packaging'/'Update.ps1','Install.ps1')
    z.writestr('README.txt','Legacy updater only. For manual installation download '+archive.name)
for file in (archive,bridge):
    with ZipFile(file) as z:
        if z.testzip() is not None:
            raise ValueError('ZIP verification failed')
    digest=sha256(file.read_bytes()).hexdigest()
    file.with_suffix('.zip.sha256').write_text(f'{digest}  {file.name}\n',encoding='ascii')
    print(file.name,digest)
