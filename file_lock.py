import sys
if sys.platform!='win32':
    from fcntl import flock,LOCK_EX,LOCK_NB
else:
    import msvcrt
    LOCK_EX=1
    LOCK_NB=2
    def flock(stream, flags):
        stream.seek(0)
        mode=msvcrt.LK_NBLCK if flags&LOCK_NB else msvcrt.LK_LOCK
        try:
            msvcrt.locking(stream.fileno(),mode,1)
        except OSError as error:
            if flags&LOCK_NB:
                raise BlockingIOError(error.errno,error.strerror) from error
            raise
