"""Run all current tests/migrations on isolated PostgreSQL; no live OpenAI calls."""
from scripts.check_stage2 import main
import os

if __name__=='__main__':
    os.environ['CHECK_AI_CONCURRENCY']='1'
    main()
