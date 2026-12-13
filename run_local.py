"""Local-only desktop launcher. Vercel loads index.py directly."""
import socket
import webbrowser

import uvicorn


def main():
    from index import app
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        address = f"http://127.0.0.1:{port}"
        print(f"GUARD is running at {address}. Keep this window open. Press Ctrl+C to stop.", flush=True)
        webbrowser.open(address)
        uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port,
                                      access_log=False)).run(sockets=[listener])


if __name__ == "__main__":
    main()
