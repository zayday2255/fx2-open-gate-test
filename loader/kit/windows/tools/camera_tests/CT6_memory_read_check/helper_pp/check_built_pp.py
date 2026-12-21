r"""helper/check_built.py (unchanged) on a library of this folder's designs: it reads expected_pb_<design>.h next to its own file and the
design under <map>/modding/designs, so it is run here with its module path pointed at this folder (nothing else differs). The label
slots of this branch are in the data segment (the design's "label_slots"); check_built's own label check covers the first segment's, and
its "each byte entry is in the file once" covers these. Offline; sends nothing.

  C:\Python313\python.exe -B -P camera_tests\CT6_memory_read_check\helper_pp\check_built_pp.py ..\helper_fx2\libJit_fx2_U37.so 37 dsqmenu_fx2_v1
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main():
    lib, level, design = sys.argv[1], sys.argv[2], sys.argv[3]
    os.environ["CT6_DESIGN"] = design
    sys.path.insert(0, str(HERE.parent / "helper"))
    import check_built as cb
    cb.__file__ = str(HERE / "check_built.py")          # here = this folder (its header), here.parents[2] = the map (the design)
    sys.argv = [cb.__file__, str(Path(lib).resolve()), level]
    cb.main()


if __name__ == "__main__":
    main()
