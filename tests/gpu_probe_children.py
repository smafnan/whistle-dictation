"""Stand-ins for the GPU probe's child process (models._report_gpus).

Spawned children import this module by name, so it must stay importable from tests/.
"""
import os
import time

# Set to the test process's id: any other process importing this module is a probe child,
# which then ends before it takes its end of the pipe.
if os.environ.get("WHISTLE_TEST_PROBE_DIES_AT_START", str(os.getpid())) != str(os.getpid()):
    os._exit(3)


def answer(engine, sender):
    sender.send([("Test card", 123)])
    sender.close()


def hang(engine, sender):
    time.sleep(60)
