"""Entry point PyInstaller freezes into DropCatch.exe and dropcatch-cli.exe."""
import multiprocessing

if __name__ == "__main__":
    multiprocessing.freeze_support()  # bulk scoring starts worker copies of this program
    from dropcatch.desktop import main

    main()
