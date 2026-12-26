"""Check configuration locally without displaying credentials or making a request."""
from language import MODEL, available

if __name__ == '__main__':
    print('GPT model:', MODEL)
    print('OPENAI_API_KEY configured' if available() else 'Set OPENAI_API_KEY or enter a temporary key in the local UI.')
