#!/bin/sh
# Run on the operator's trusted enrollment machine. Never distribute its CA key.
set -eu
umask 077
dir=$1
kind=$2
name=$3
case "$name" in ''|*[!A-Za-z0-9._-]*) echo 'Expected a simple identity name or IPv4 address' >&2; exit 2;; esac
mkdir -p "$dir"
cd "$dir"
case "$kind" in
  client)
    if [ ! -f client-ca.crt ]; then
      test ! -e client-ca.key
      openssl req -new -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes \
        -keyout client-ca.key -out client-ca.crt -days 365 -subj '/CN=Constellation operator enrollment' \
        -addext 'basicConstraints=critical,CA:true,pathlen:0' -addext 'keyUsage=critical,keyCertSign,cRLSign'
    fi
    mkdir "client-$name"
    cd "client-$name"
    openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -keyout client.key -out client.csr -subj "/CN=$name"
    printf '%s\n' 'basicConstraints=critical,CA:false' 'keyUsage=critical,digitalSignature' 'extendedKeyUsage=clientAuth' > extensions
    openssl x509 -req -in client.csr -CA ../client-ca.crt -CAkey ../client-ca.key -set_serial "0x$(openssl rand -hex 16)" \
      -days 90 -extfile extensions -out client.crt
    openssl rand -base64 24 > import-password
    openssl pkcs12 -export -legacy -in client.crt -inkey client.key -certfile ../client-ca.crt \
      -name "Constellation operator $name" -passout file:import-password -out operator.p12
    rm client.csr extensions
    ;;
  server)
    mkdir "server-$name"
    cd "server-$name"
    openssl req -x509 -new -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes \
      -keyout server.key -out server.crt -days 180 -subj "/CN=$name" \
      -addext "subjectAltName=IP:$name" -addext 'basicConstraints=critical,CA:false' \
      -addext 'keyUsage=critical,digitalSignature' -addext 'extendedKeyUsage=serverAuth'
    ;;
  *) echo 'Select client or server' >&2; exit 2;;
esac
