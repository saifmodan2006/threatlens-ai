from pathlib import Path
import nbformat
from nbclient import NotebookClient

for path in sorted(Path("notebooks").glob("*.ipynb")):
    book = nbformat.read(path, as_version=4)
    NotebookClient(book, timeout=180, kernel_name="python3",
                   resources={"metadata":{"path":str(path.parent.resolve())}}).execute()
    print(path.name, "passed", flush=True)
