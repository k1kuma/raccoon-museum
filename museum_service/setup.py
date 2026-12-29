"""Initialize and seed only the explicitly configured demo database."""
from .database import initialize, seed_demo

if __name__ == "__main__":
    initialize()
    seed_demo()
    print("Initialized two sample leagues in the dedicated demo database.")
