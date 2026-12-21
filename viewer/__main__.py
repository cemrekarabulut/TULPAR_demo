"""`python -m viewer <replay.jsonl>`: replay'i salt okunur açar ve özetini yazar."""
import sys

from viewer.replay_reader import main

sys.exit(main(sys.argv[1:]))
