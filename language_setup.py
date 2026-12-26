"""Check the operator configuration without exposing the service or sending credentials."""
from language import base_url, unencrypted

if __name__ == '__main__':
    try:
        base_url()
        print('Model service configured. Transport:', 'HTTP (plaintext)' if unencrypted() else 'HTTPS')
    except ValueError:
        print('Set IA_MODEL_BASE_URL or create .env.model-url next to app.py.')
