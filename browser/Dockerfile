FROM mcr.microsoft.com/playwright:v1.52.0-noble

# Install PulseAudio for virtual audio devices
RUN apt-get update && \
    apt-get install -y --no-install-recommends pulseaudio dbus && \
    rm -rf /var/lib/apt/lists/*

# PulseAudio config: virtual sink + source only, no real hardware
COPY pulse/default.pa /etc/pulse/system.pa
COPY pulse/client.conf /etc/pulse/client.conf
COPY pulse/daemon.conf /etc/pulse/daemon.conf

COPY cdp_proxy.py /usr/local/bin/cdp_proxy.py
COPY entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh

CMD ["/usr/local/bin/entrypoint.sh"]
