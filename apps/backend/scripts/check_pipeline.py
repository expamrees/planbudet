"""Run all current isolated PostgreSQL checks, including durable delivery."""
import os
from scripts.check_stage2 import main

if __name__=='__main__':
    os.environ['CHECK_AI_CONCURRENCY']='1'
    main()
