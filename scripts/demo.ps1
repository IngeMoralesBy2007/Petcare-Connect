# Verificación completa por el EDGE en Windows PowerShell (Docker Compose real).
# Uso:  .\scripts\demo.ps1 [URL_BASE]
param([string]$Base = "http://localhost")

$ErrorActionPreference = "Stop"

function Tok($u) {
    (Invoke-RestMethod -Method Post -Uri "$Base/auth/token" -ContentType "application/json" `
        -Body "{`"usuario`":`"$u`",`"clave`":`"CAMBIEME-$u`"}").access_token
}

function Llamar($m, $ruta, $tok, $cuerpo) {
    $p = @{ Method = $m; Uri = "$Base$ruta"; UseBasicParsing = $true; ContentType = "application/json" }
    if ($tok) { $p.Headers = @{ Authorization = "Bearer $tok" } }
    if ($cuerpo) { $p.Body = $cuerpo }
    try {
        $r = Invoke-WebRequest @p
        Write-Output "$m $ruta -> $($r.StatusCode)  instancia=$($r.Headers['X-Instancia'])"
        return $r
    }
    catch {
        $code = if ($_.Exception.Response) { $_.Exception.Response.StatusCode.value__ } else { "ERR" }
        Write-Output "$m $ruta -> $code"
        return $null
    }
}

$ana = Tok "ana"; $beto = Tok "beto"; $luna = Tok "luna"

Write-Output "`n== 1. Sin token (esperado 401)"
Llamar GET "/v1/negocios" $null $null

Write-Output "`n== 2. Busqueda por cercania (200)"
$busq = Llamar GET "/v1/negocios?lat=4.65&lng=-74.06&radio_km=5&q=peluqueria" $ana $null
$busq[0]
$busq[1].Content

Write-Output "`n== 3. Balanceo entre replicas (C2)"
1..4 | ForEach-Object { Llamar GET "/v1/negocios" $ana $null } | Where-Object { $_ -is [string] }

Write-Output "`n== 4. Luna registra negocio (201)"
$n = Llamar POST "/v1/negocios" $luna '{"nombre":"Veterinaria Luna","tipo":"VETERINARIA","descripcion":"Consulta y peluqueria canina","direccion":"Cra 10 # 20-30, Bogota","lat":4.65,"lng":-74.06,"servicios":["peluqueria","vacunacion"]}'
$n[0]
$nid = ($n[1].Content | ConvertFrom-Json).id
Write-Output "negocio creado: $nid"

Write-Output "`n== 5. Ana envia solicitud (201) y repite (409)"
$s = Llamar POST "/v1/solicitudes" $ana "{`"negocio_id`":$nid,`"servicio`":`"peluqueria`",`"mensaje`":`"Quiero cita`",`"telefono`":`"3001234567`"}"
$s[0]
$sid = ($s[1].Content | ConvertFrom-Json).id
Llamar POST "/v1/solicitudes" $ana "{`"negocio_id`":$nid,`"servicio`":`"peluqueria`",`"mensaje`":`"otra`",`"telefono`":`"3001234567`"}"

Write-Output "`n== 6. Anti-BOLA (404) y Scope insuficiente (403)"
Llamar GET "/v1/solicitudes/$sid" $beto $null
Llamar GET "/v1/solicitudes/recibidas" $ana $null

Write-Output "`n== 7. Luna atiende y /v1/inicio agrega (200)"
Llamar PATCH "/v1/solicitudes/$sid/estado" $luna '{"estado":"CONTACTADA"}' | Where-Object { $_ -is [string] }
$ini = Llamar GET "/v1/inicio?lat=4.65&lng=-74.06" $ana $null
$ini[0]
$ini[1].Content

Write-Output "`n== 8. Ruta deprecada /v0/inicio (Deprecation + Sunset + Link)"
$v0 = Invoke-WebRequest -Uri "$Base/v0/inicio" -UseBasicParsing
Write-Output "Status=$($v0.StatusCode) Deprecation=$($v0.Headers['Deprecation']) Sunset=$($v0.Headers['Sunset']) Link=$($v0.Headers['Link'])"

Write-Output "`n== 9. Solo edge publicado (C1: puertos 8001 y 8002 deben fallar)"
foreach ($puerto in 8001, 8002) {
    try {
        $r = Invoke-WebRequest -Uri "http://localhost:$puerto/health/live" -TimeoutSec 2 -UseBasicParsing
        Write-Output "ALERTA puerto $puerto respondio $($r.StatusCode)"
    }
    catch {
        Write-Output "Puerto $puerto bloqueado desde anfitrion (correcto)"
    }
}

Write-Output "`n== 10. Rate limit en el edge (C4: rafaga debe producir 429)"
python -c "
import urllib.request, urllib.error, concurrent.futures, collections
def hit(_):
    try:
        with urllib.request.urlopen('$Base/v0/inicio', timeout=2) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return 0
with concurrent.futures.ThreadPoolExecutor(max_workers=20) as ex:
    c = collections.Counter(ex.map(hit, range(60)))
for k, v in sorted(c.items()):
    print(f'HTTP {k}: {v} respuestas')
"
