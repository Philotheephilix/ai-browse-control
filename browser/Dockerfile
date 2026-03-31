FROM mcr.microsoft.com/playwright:v1.52.0-noble

COPY cdp_proxy.py /usr/local/bin/cdp_proxy.py

CMD ["sh", "-c", "chrome=$(find /ms-playwright -name chrome -type f | head -1); python3 /usr/local/bin/cdp_proxy.py --listen-port 9222 --target-port 9223 & exec \"$chrome\" --no-sandbox --disable-dev-shm-usage --disable-gpu --remote-debugging-port=9223 --headless"]
