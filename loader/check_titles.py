"""Compile the actual banner compositor without hardware I/O."""
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
sd=Path('kit/windows/tools/camera_tests/CT6_memory_read_check/helper_fx2/sdboot')
s=(sd/'fx2boot_msg.c').read_text()
c='#include <assert.h>\n#include <string.h>\n#include <stdio.h>\n'
c+=s[s.index('#define OSD_W'):s.index('#define NR_openat')]
c+='static char msg[MAX_CHARS+1];\n'+s[s.index('#include "fx2boot_ui.h"'):s.index('/* ---- the camera application')]
c+='''
int main(void){
    for (unsigned i=0;i<sizeof quick/sizeof quick[0];i++){
        strcpy(msg,quick[i].in);
        compose();
        assert(!strcmp(title,quick[i].title) && show_ns==650000000ULL);
        assert(ui_x0+ui_w<=640 && ui_y0+ui_h<=480);
        printf("PASS %s %ux%u 650ms\\n",title,ui_w,ui_h);
    }
    strcpy(msg,"DO NOT RECORD");compose();
    assert(!strcmp(title,"Do Not Record") && show_ns==1500000000ULL);
    strcpy(msg,"C1 FAILED: GATE OFF");compose();assert(show_ns==1500000000ULL);
    puts("PASS warnings 1500ms");
}
'''
with TemporaryDirectory() as tmp:
    exe=Path(tmp)/'check'
    subprocess.run(['cc','-I',sd,'-x','c','-','-o',exe],text=True,input=c,check=True)
    subprocess.run([exe],check=True)
