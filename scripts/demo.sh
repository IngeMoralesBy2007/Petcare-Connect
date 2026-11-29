#!/usr/bin/env bash
# Recorrido de demostración por el EDGE. Uso:  scripts/demo.sh [URL_BASE]   (por defecto http://localhost)
# Requiere: curl y python3. Las claves de ejemplo son las de .env.example.
set -u
BASE="${1:-http://localhost}"
j() { python3 -c "import sys,json; d=json.load(sys.stdin); print(eval(sys.argv[1]))" "$1"; }
tok() { curl -s -X POST "$BASE/auth/token" -H 'Content-Type: application/json' -d "{\"usuario\":\"$1\",\"clave\":\"CAMBIEME-$1\"}" | j "d['access_token']"; }
paso() { printf '\n\033[1m== %s\033[0m\n' "$1"; }

ANA=$(tok ana); BETO=$(tok beto); LUNA=$(tok luna)

paso "1. Sin token -> 401"
curl -s -o /dev/null -w "%{http_code}\n" "$BASE/v1/negocios"

paso "2. Ana busca 'peluquería' cerca de Chapinero (por el edge, hacia negocios)"
curl -s "$BASE/v1/negocios?lat=4.65&lng=-74.06&radio_km=5&q=peluquer%C3%ADa" -H "Authorization: Bearer $ANA" -D - -o /tmp/pc_busq.json | grep -i -E "^HTTP|x-instancia"
python3 -c "import json; [print(' -', n['nombre'], n['distancia_km'], 'km', n['servicios']) for n in json.load(open('/tmp/pc_busq.json'))['items']]"

paso "3. Dos llamadas seguidas: ¿responden réplicas distintas? (C2)"
for i in 1 2 3 4; do curl -s -o /dev/null -D - "$BASE/v1/negocios" -H "Authorization: Bearer $ANA" | grep -i x-instancia; done

paso "4. Luna (negocio) registra su veterinaria"
NID=$(curl -s -X POST "$BASE/v1/negocios" -H "Authorization: Bearer $LUNA" -H 'Content-Type: application/json' \
  -d '{"nombre":"Veterinaria Luna","tipo":"VETERINARIA","descripcion":"Consulta y peluquería canina","direccion":"Cra 10 # 20-30, Bogotá","lat":4.65,"lng":-74.06,"servicios":["peluquería","vacunación"]}' | j "d['id']")
echo "negocio creado: $NID"

paso "5. Ana pide que Luna la contacte (BFF -> solicitudes -> negocios)"
curl -s -X POST "$BASE/v1/solicitudes" -H "Authorization: Bearer $ANA" -H 'Content-Type: application/json' \
  -d "{\"negocio_id\":$NID,\"servicio\":\"peluquería\",\"mensaje\":\"Quiero cita para mi perro\",\"telefono\":\"3001234567\"}" -w "\nHTTP %{http_code}\n"

paso "6. Ana repite la misma solicitud -> 409"
curl -s -o /dev/null -w "%{http_code}\n" -X POST "$BASE/v1/solicitudes" -H "Authorization: Bearer $ANA" -H 'Content-Type: application/json' \
  -d "{\"negocio_id\":$NID,\"mensaje\":\"otra vez\",\"telefono\":\"3001234567\"}"

paso "7. Beto intenta leer la solicitud 1 de Ana -> 404 (anti-BOLA)"
curl -s -o /dev/null -w "%{http_code}\n" "$BASE/v1/solicitudes/1" -H "Authorization: Bearer $BETO"

paso "8. Luna ve la solicitud (con teléfono) y la marca CONTACTADA"
curl -s "$BASE/v1/solicitudes/recibidas" -H "Authorization: Bearer $LUNA"; echo
curl -s -X PATCH "$BASE/v1/solicitudes/1/estado" -H "Authorization: Bearer $LUNA" -H 'Content-Type: application/json' -d '{"estado":"CONTACTADA","nota":"Llamé a Ana"}'; echo

paso "9. Pantalla de inicio de Ana (BFF agrega negocios + mis solicitudes)"
curl -s "$BASE/v1/inicio?lat=4.65&lng=-74.06" -H "Authorization: Bearer $ANA" -D - | grep -i -E "^HTTP|x-degradado|negocios|degradado" | cut -c1-200

paso "10. Ruta antigua /v0/inicio -> cabeceras Deprecation y Sunset (C4)"
curl -s -D - -o /dev/null "$BASE/v0/inicio" | grep -i -E "^HTTP|deprecation|sunset|link"

paso "11. Solo el edge está publicado (C1): el puerto directo de un core no responde; el edge solo enruta sus prefijos"
curl -s -o /dev/null -m 3 -w "puerto 8001 (negocios) directo: %{http_code}  (000 = sin respuesta: no está publicado)\n" http://localhost:8001/health/live
curl -s -o /dev/null -m 3 -w "puerto 8002 (solicitudes) directo: %{http_code}\n" http://localhost:8002/health/live
curl -s -o /dev/null -w "ruta que el edge no publica (/health/ready): %{http_code}\n" "$BASE/health/ready"

paso "12. Ráfaga contra el edge -> 429 rate limit (C4)"
seq 1 60 | xargs -P 20 -I{} curl -s -o /dev/null -w "%{http_code}\n" "$BASE/v0/inicio" | sort | uniq -c
