from pathlib import Path
import runpy
runpy.run_path(str(Path(__file__).with_name('U2-launch.py')),run_name='__main__')
