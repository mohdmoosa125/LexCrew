"""LexSentinel, the Legal Knowledge Guardian.

A separate maintenance layer for the LexCrew legal library. It reads the Acts and judgments the
chatbot already holds (read-only), finds every law and judgment they cite, and lists what the
library does not hold. The chatbot never imports this package, so it keeps working when
LexSentinel is stopped or broken.

    "C:/RAG System/.venv/Scripts/python.exe" -m lexsentinel run
    "C:/RAG System/.venv/Scripts/python.exe" -m lexsentinel report
"""
__version__ = "0.1.0"
EXTRACTOR_VERSION = "roots-8"          # bump when extract.py changes what it finds: every document is read again
