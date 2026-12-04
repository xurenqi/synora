"""Optional loopback listener for an already authenticated business host.

No CLI, migration, worker activation, credential provisioning or public routes.
The embedding application controls its original runtime and activation lock.
"""
from contextlib import contextmanager
import socket
from threading import Thread
import time

from .business_host import business_host


@contextmanager
def business_listener(website, *, website_origin, policy_path, port,
                      live=None, choices=None, cognition_review=None):
    """Start and stop the independent business MCP listener with its host.

    Only IPv4 loopback can be bound. Port zero is useful for isolated tests.
    A trusted external proxy is required for any HTTPS client access.
    """
    if type(port) is not int or not 0 <= port <= 65535:
        raise ValueError("invalid loopback port")
    import uvicorn

    with business_host(website, website_origin=website_origin,
                       policy_path=policy_path, live=live, choices=choices,
                       cognition_review=cognition_review) as app:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", port))
            sock.listen(64)
            bound_port = sock.getsockname()[1]
            config = uvicorn.Config(app, host="127.0.0.1", port=bound_port,
                loop="asyncio", lifespan="on", proxy_headers=False,
                access_log=False, log_level="warning",
                timeout_keep_alive=5, timeout_graceful_shutdown=10)
            server = uvicorn.Server(config)
            errors = []

            def run():
                try:
                    server.run(sockets=[sock])
                except BaseException:
                    errors.append(True)

            thread = Thread(target=run, daemon=True)
            thread.start()
            try:
                deadline = time.monotonic() + 10
                while not server.started and thread.is_alive() and time.monotonic() < deadline:
                    time.sleep(0.02)
                if not server.started or errors or not thread.is_alive():
                    raise RuntimeError("business listener did not start")
                yield bound_port
            finally:
                server.should_exit = True
                thread.join(15)
                if thread.is_alive():
                    server.force_exit = True
                    thread.join(5)
                if thread.is_alive() or errors:
                    raise RuntimeError("business listener shutdown failed")
