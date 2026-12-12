from pathlib import Path
root=Path(__file__).resolve().parents[1]
cfg=root/'Core/Inc/obc_config.h'
text=cfg.read_text()
if not all((root/'Middlewares/FatFs'/p).exists() for p in ('ff.c','ff.h','diskio.h')):
 raise SystemExit('Missing downloaded FatFs files')
cfg.write_text(text.replace('#define OBC_ENABLE_FATFS 0','#define OBC_ENABLE_FATFS 1'))
project=root/'STM32CubeIDE/.project'
s=project.read_text()
key='<name>Application/User/Core/ff.c</name>'
if key not in s:
 s=s.replace('</linkedResources>', """<link>
 <name>Application/User/Core/ff.c</name>
 <type>1</type>
 <locationURI>PARENT-1-PROJECT_LOC/Middlewares/FatFs/ff.c</locationURI>
 </link>
 </linkedResources>""")
 project.write_text(s)
for p in (root/'STM32CubeIDE/.cproject',):
 s=p.read_text()
 # FatFs headers are located in ../../Middlewares/FatFs relative to STM32CubeIDE
 if '../../Middlewares/FatFs' not in s:
  s=s.replace('value="../../Core/Inc"', 'value="../../Core/Inc"/>\n<listOptionValue builtIn="false" value="../../Middlewares/FatFs"', 0) if False else s
  # Insert after each Core/Inc include path
  s=s.replace('<listOptionValue builtIn="false" value="../../Core/Inc"/>', '<listOptionValue builtIn="false" value="../../Core/Inc"/>\n<listOptionValue builtIn="false" value="../../Middlewares/FatFs"/>')
  p.write_text(s)
print('FatFs enabled.')
