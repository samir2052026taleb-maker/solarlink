"""Entry point for the Windows .exe."""
import sys
from solarlink.server import main

if __name__ == "__main__":
    main(sys.argv[1:])
