"""One-shot environment setup for Google Colab (or any fresh machine).

    python scripts/colab_setup.py            # core + privacy + Groq
    python scripts/colab_setup.py --all      # + Ollama client, FlashRank, sentence-transformers, Cohere
If Colab says "restart runtime" after installing, restart it and re-run the bootstrap cell.
"""
import subprocess
import sys

CORE = ["pypdf", "cryptography", "chromadb", "pandas", "matplotlib", "presidio-analyzer", "spacy",
        "langchain-groq", "pytest"]
EXTRA = ["langchain-ollama", "flashrank", "sentence-transformers", "cohere", "streamlit"]


def pip(*pkgs):
    print("pip install", *pkgs)
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", *pkgs])


def main():
    pip(*CORE)
    if "--all" in sys.argv:
        pip(*EXTRA)
    try:
        import spacy

        spacy.load("en_core_web_sm")
        print("spaCy model en_core_web_sm: OK")
    except Exception:
        print("Downloading spaCy model en_core_web_sm ...")
        subprocess.check_call([sys.executable, "-m", "spacy", "download", "en_core_web_sm"])
    print("\nSetup complete.")


if __name__ == "__main__":
    main()
