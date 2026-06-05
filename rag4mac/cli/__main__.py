"""用法: python -m rag4mac.cli \"你的问题\""""

import sys

from rag4mac.cli.query import main

if __name__ == "__main__":
    sys.exit(main())
