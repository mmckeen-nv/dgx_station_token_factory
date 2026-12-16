FROM swarm-portfolio-worker:20261027
USER 0:0
RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources && apt-get update && sed -i "1s| -T| -T -I/usr/share/perl5|" /usr/sbin/adduser /usr/sbin/addgroup && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends paraview python3-paraview xvfb xauth libgl1-mesa-dri libgomp1 python3-numpy && rm -rf /var/lib/apt/lists/*
