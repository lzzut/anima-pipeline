"""Run local tools with ``python -m anima_pipeline custom|studio|auto|artdesk``."""

import argparse
import sys


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("custom", "studio", "auto", "artdesk"):
        mode, rest = argv[0], argv[1:]
        if mode == "custom":
            from anima_pipeline.cli.custom_entry import main as run
            return run(rest)
        if mode == "studio":
            from anima_pipeline.cli.custom_entry import main as run
            return run(["--studio", *rest])
        if mode == "auto":
            from anima_pipeline.cli.pipeline_character import main as run
            return run(rest)
        from artdesk.server import main as run
        return run(rest)
    parser = argparse.ArgumentParser(description="Anima Pipeline 统一命令行入口。")
    parser.add_argument(
        "mode",
        choices=("custom", "studio", "auto", "artdesk"),
        help="custom：自选菜单；studio：多模型场景工作流；auto：自动选角；artdesk：可视化控制台",
    )
    parser.parse_args(argv)


if __name__ == "__main__":
    main()
