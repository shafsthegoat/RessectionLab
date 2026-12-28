"""Windows stand-in for the whole-file locks the engine takes through fcntl.flock."""
import msvcrt
import os
import time

LOCK_EX, LOCK_NB, LOCK_UN = 2, 4, 8


def flock(file, operation):
    fd = file if isinstance(file, int) else file.fileno()
    position = os.lseek(fd, 0, os.SEEK_CUR)
    try:
        while True:
            os.lseek(fd, 0, os.SEEK_SET)
            try:
                return msvcrt.locking(fd, msvcrt.LK_UNLCK if operation & LOCK_UN else msvcrt.LK_NBLCK, 1)
            except PermissionError as error:
                if operation & (LOCK_NB | LOCK_UN):
                    raise BlockingIOError(error.errno, error.strerror) from error
                time.sleep(0.05)
    finally:
        os.lseek(fd, position, os.SEEK_SET)
