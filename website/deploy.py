"""把 website/dist 发布到 GitHub Pages（gh-pages 分支）。

用法：
    python website/build.py --check     # 先构建并做 SEO 自检
    python website/deploy.py            # 再发布

做法：在系统临时目录里建一个独立仓库，拉取远端 gh-pages 分支（没有就新建），
清空后把 dist 里的全部文件拷进去，提交并推送。不动主仓库的工作区。
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "website" / "dist"
BRANCH = "gh-pages"
MESSAGE = "发布官网"


def git(*args: str, cwd: Path, check: bool = True) -> subprocess.CompletedProcess:
    print("$ git", " ".join(args), flush=True)
    return subprocess.run(
        ["git", *args], cwd=str(cwd), text=True, capture_output=True, check=check
    )


def main() -> int:
    if not (DIST / "index.html").exists():
        print("没有找到 website/dist/index.html，请先运行：python website/build.py")
        return 1

    remote = git("remote", "get-url", "origin", cwd=ROOT).stdout.strip()
    tmp = Path(tempfile.mkdtemp(prefix="dialfile-ghpages-"))
    print(f"临时目录：{tmp}")
    try:
        git("init", "-q", cwd=tmp)
        git("remote", "add", "origin", remote, cwd=tmp)
        git("config", "user.name", "DialFile Deploy", cwd=tmp)
        git("config", "user.email", "deploy@users.noreply.github.com", cwd=tmp)

        fetched = git("fetch", "-q", "--depth=1", "origin", BRANCH, cwd=tmp, check=False)
        if fetched.returncode == 0:
            git("checkout", "-q", "-b", BRANCH, "FETCH_HEAD", cwd=tmp)
            for item in tmp.iterdir():
                if item.name == ".git":
                    continue
                shutil.rmtree(item) if item.is_dir() else item.unlink()
        else:
            print("远端还没有 gh-pages 分支，新建一个。")
            git("checkout", "-q", "--orphan", BRANCH, cwd=tmp)

        for item in DIST.iterdir():
            target = tmp / item.name
            shutil.copytree(item, target) if item.is_dir() else shutil.copy2(item, target)

        git("add", "-A", cwd=tmp)
        status = git("status", "--porcelain", cwd=tmp).stdout.strip()
        if not status:
            print("远端内容与本地一致，无需发布。")
            return 0
        git("commit", "-q", "-m", MESSAGE, cwd=tmp)
        git("push", "origin", BRANCH, cwd=tmp)
        print("已推送到", BRANCH)
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
