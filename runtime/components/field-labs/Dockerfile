FROM swarm-portfolio-worker:20261027
USER 0:0
RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources && apt-get update && PATH=/usr/sbin:/usr/bin:/sbin:/bin PERL5LIB=/usr/share/perl5 DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends g++ && rm -rf /var/lib/apt/lists/*
USER 1000:1000
