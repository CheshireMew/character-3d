"""Run this script in the Blender text editor to enable the sidebar for this session."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from form3d import hair
hair.register()
