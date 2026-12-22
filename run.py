import os
import sys

os.environ.setdefault("QT_API", "pyside6")

from q3d.app import main

if __name__ == "__main__":
    sys.exit(main(sys.argv))
