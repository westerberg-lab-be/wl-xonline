# Dependencies

One line per dependency: what it is for, its license, and where and when the license was read.
A new dependency needs a one-line reason in `pyproject.toml`, a `third_party` (or `requires`) entry
in `wl.yaml`, and a line here, in the same commit (CLAUDE.md, "Dependency policy"). A license not
read from the project's own files is marked UNVERIFIED.

## Runtime

- **Python** (`>=3.11`) — the floor wl-xeval and wl-xcon share; `tomllib` reads a task's declaration. License: the Python Software Foundation License Version 2, the `LICENSE.txt` shipped with Python 3.13.9, read 2026-12-06.
- **pyzmq** (`>=26.4`) — the SUB end of wl-xcon's trial stream; the floor is wl-xcon's `console` extra's. License: `BSD-3-Clause`, the `License-Expression` of pyzmq 27.3.0's wheel, with its `LICENSE.md`; the wheel also bundles libzmq (`LICENSE.zeromq.txt`, Mozilla Public License 2.0), libsodium (`LICENSE.libsodium.txt`, ISC) and tornado's license text (`LICENSE.tornado.txt`, Apache-2.0), read 2026-12-06.

- **wl-xeval** (pinned to `ea73276b901cb4a50a7e3cb8717d2232d6dacca0`, its `build-1`) — the live blocks are its own, run by its runner on the trials seen; installed from GitHub at the pin, and its checkout at the pin read for its session fixtures in tests. Repinned to a commit on its `main` before this package's merge (XO-007). License: Apache-2.0; its `LICENSE` is a byte copy of this repository's, compared 2026-12-06.
- **pydantic** (`>=2`) — the views' models; wl-xeval's report models, which a view carries, are pydantic 2 too. License: MIT, the `License-Expression` of pydantic 2.14.4's wheel, read 2026-12-06.
- **numpy** and **matplotlib**, wl-xeval's own dependencies, installed with it and not imported here directly (`wlxo run` renders a figure with wl-xeval's `render_png`, which imports matplotlib): numpy `BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0`, the `License-Expression` of numpy 2.5.5's wheel; matplotlib the Matplotlib License, a PSF-based permissive license ("License agreement for matplotlib versions 1.3.0 and later", the `License` field of matplotlib 3.11.2's wheel). Both read 2026-12-06.

## Development and tests

- **pytest** (`>=8`, extra `dev`) — the suite. License: MIT, the `License-Expression` of pytest 9.2.0's wheel, read 2026-12-06.
- **coverage** (`>=7.10`, extra `dev`) — what the suite covers, and the mutation harness's map (`tools/suite_progress/coverage.ini` needs 7.10's `patch = subprocess`). License: Apache-2.0, the `License` field of coverage 7.18.0's wheel, read 2026-12-06.
- **pyyaml** (`>=6`, extra `test`) — what wl-preproc's readers need in order to import, and how `tests/test_skeleton.py` reads `wl.yaml`. License: MIT, the `License` field of PyYAML 6.0.4's wheel, read 2026-12-06.
- **numpy** (`>=1.24`, extra `test`) — what wl-xcon's simulated sessions import, which `tests/test_stream_contract.py` streams; the floor is wl-xcon's. License: `BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0`, the `License-Expression` of numpy 2.5.5's wheel, read 2026-12-06.

## Lab packages (checkouts, not installed by `pip install -e .`)

- **wl-xcon** — its trial stream, and its simulated sessions in tests; read from `main`. License: Apache-2.0; this repository's `LICENSE` is a byte copy of its file (`tests/test_skeleton.py`).
- **wl-xtasks** — each task's analysis declaration. License: Apache-2.0, as GitHub reports for westerberg-lab-be/wl-xtasks, read 2026-12-06.
- **wl-preproc** — imported by wl-xeval's rig-record reader, which the tests hold the live rows to (the live PC imports none of it); CI checks out its `main`, as wl-xcon's CI does. License: Apache-2.0, as GitHub reports for westerberg-lab-be/wl-preproc, read 2026-12-06.
- **wl-sync** — imported by wl-preproc's readers; CI installs it alone at the commit wl-preproc's `pyproject.toml` pins. License: Apache-2.0, as GitHub reports for westerberg-lab-be/wl-sync, read 2026-12-06.
