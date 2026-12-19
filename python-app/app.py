import logging
import math
import os
import socket
import time
from concurrent.futures import ThreadPoolExecutor

import requests
from flask import Flask, jsonify, request

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)

app = Flask(__name__)


def count_primes_for(duration):
    start = time.monotonic()
    count = 0
    num = 2
    while time.monotonic() - start < duration:
        is_prime = True
        limit = int(math.isqrt(num))
        for divisor in range(2, limit + 1):
            if num % divisor == 0:
                is_prime = False
                break
        if is_prime:
            count += 1
        num += 1
    elapsed = round(time.monotonic() - start, 2)
    return count, elapsed


@app.route("/api/message")
def api_message():
    return jsonify(
        {
            "message": "Hello from Python!",
            "application": "Kubernetes homework",
        }
    )


@app.route("/api/info")
def api_info():
    return jsonify(
        {
            "hostname": socket.gethostname(),
            "version": "1.0",
        }
    )


@app.route("/api/compute")
def api_compute():
    raw_seconds = request.args.get("seconds", default="5")
    try:
        seconds = float(raw_seconds)
    except ValueError:
        seconds = 5.0
    if seconds <= 0:
        seconds = 1.0
    seconds = min(seconds, 15.0)
    result, elapsed = count_primes_for(seconds)
    return jsonify(
        {
            "hostname": socket.gethostname(),
            "execution time": elapsed,
            "calculation": "prime numbers",
            "result": result,
        }
    )


@app.route("/health")
def health():
    return jsonify({"status": "ok"}), 200


def send_compute_request(backend_url, compute_duration):
    try:
        response = requests.get(
            f"{backend_url}/api/compute",
            params={"seconds": compute_duration},
            timeout=compute_duration + 15,
        )
        logging.info("status=%s body=%s", response.status_code, response.text.strip())
    except requests.RequestException as exc:
        logging.error("request_error=%s", exc)


def run_load_generator():
    backend_url = os.environ["BACKEND_URL"].rstrip("/")
    request_interval = float(os.environ["REQUEST_INTERVAL"])
    compute_duration = int(os.environ["COMPUTE_DURATION"])
    concurrent_requests = int(os.environ["CONCURRENT_REQUESTS"])
    logging.info(
        "started backend=%s interval=%s duration=%s concurrency=%s",
        backend_url,
        request_interval,
        compute_duration,
        concurrent_requests,
    )
    while True:
        with ThreadPoolExecutor(max_workers=concurrent_requests) as executor:
            futures = [
                executor.submit(send_compute_request, backend_url, compute_duration)
                for _ in range(concurrent_requests)
            ]
            for future in futures:
                future.result()
        time.sleep(request_interval)


if __name__ == "__main__":
    mode = os.environ.get("APP_MODE", "server")
    if mode == "server":
        app.run(host="0.0.0.0", port=5000, threaded=True)
    elif mode == "load-generator":
        run_load_generator()
    else:
        raise ValueError(f"Unsupported APP_MODE: {mode}")
