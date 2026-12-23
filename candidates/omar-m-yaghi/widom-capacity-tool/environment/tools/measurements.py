import json
import sys
from pathlib import Path
print(json.dumps(json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))))
