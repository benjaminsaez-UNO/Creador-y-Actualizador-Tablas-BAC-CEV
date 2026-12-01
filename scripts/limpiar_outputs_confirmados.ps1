param([Parameter(Mandatory=$true)][string]$Plan)
$ErrorActionPreference = 'Stop'
$audit = Get-Content -LiteralPath $Plan -Raw -Encoding UTF8 | ConvertFrom-Json
$repoRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).ProviderPath
$allowedRoot = [IO.Path]::GetFullPath((Join-Path $repoRoot 'outputs')).TrimEnd('\')
if ([IO.Path]::GetFullPath($audit.raiz).TrimEnd('\') -ne $repoRoot.TrimEnd('\')) { throw 'El plan pertenece a otra carpeta.' }
$comparer = [StringComparison]::OrdinalIgnoreCase
foreach ($candidate in $audit.candidatos) {
    $targetPath = [IO.Path]::GetFullPath($candidate.ruta).TrimEnd('\')
    if (-not $targetPath.StartsWith($allowedRoot + '\', $comparer)) { throw "Ruta fuera de outputs: $targetPath" }
    if (-not (Test-Path -LiteralPath $targetPath)) { throw "Cambió el inventario: $targetPath" }
    $resolvedTarget = (Resolve-Path -LiteralPath $targetPath).ProviderPath
    if (-not $resolvedTarget.StartsWith($allowedRoot + '\', $comparer)) { throw 'El objetivo resuelto sale de outputs.' }
    foreach ($protected in $audit.conservados) {
        $keepPath = [IO.Path]::GetFullPath($protected.ruta)
        if ($keepPath -eq $targetPath -or $keepPath.StartsWith($targetPath + '\', $comparer)) { throw 'El objetivo incluye archivos protegidos.' }
    }
    $currentFiles = @(if ($candidate.directorio) { Get-ChildItem -LiteralPath $targetPath -Force -Recurse -File } else { Get-Item -LiteralPath $targetPath -Force })
    if ($currentFiles.Count -ne @($candidate.archivos).Count) { throw "Hay archivos nuevos o faltantes: $targetPath" }
    foreach ($file in $currentFiles) {
        $expected = @($candidate.archivos | Where-Object { $_.ruta -eq $file.FullName })
        if ($expected.Count -ne 1) { throw "Archivo fuera del inventario: $($file.FullName)" }
        $digest = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($digest -ne $expected[0].sha256) { throw "El archivo cambió después de auditar: $($file.FullName)" }
    }
}
foreach ($copy in $audit.copiar_antes) {
    $destination = [IO.Path]::GetFullPath($copy.destino)
    $reportRoot = [IO.Path]::GetFullPath($audit.carpeta_informe).TrimEnd('\')
    if (-not $destination.StartsWith($reportRoot + '\', $comparer)) { throw 'Destino de evidencia fuera del informe.' }
    New-Item -ItemType Directory -Path (Split-Path -Parent $destination) -Force | Out-Null
    Copy-Item -LiteralPath $copy.ruta -Destination $destination
    if ((Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash.ToLowerInvariant() -ne $copy.sha256) { throw 'Falló la copia de evidencia.' }
}
$deleted = @()
$failures = @()
$progressPath = Join-Path $audit.carpeta_informe 'progreso.json'
@{ estado='EN_CURSO'; eliminados=$deleted } | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $progressPath -Encoding UTF8
foreach ($candidate in $audit.candidatos) {
    $targetPath = [IO.Path]::GetFullPath($candidate.ruta)
    # Objetivos absolutos ya comprobados contra outputs, sus hashes y la lista protegida.
    try {
        Remove-Item -LiteralPath $targetPath -Recurse -Force
        $deleted += $candidate
        Write-Output "Eliminado: $targetPath"
    } catch {
        $failures += @{ ruta=$targetPath; error=$_.Exception.Message }
        Write-Output "Pendiente por restriccion de acceso: $targetPath"
    }
    @{ estado='EN_CURSO'; eliminados=$deleted; pendientes=$failures } | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $progressPath -Encoding UTF8
}
foreach ($protected in $audit.conservados) {
    if (-not (Test-Path -LiteralPath $protected.ruta -PathType Leaf)) { throw "Falta un archivo protegido: $($protected.ruta)" }
    if ((Get-FileHash -LiteralPath $protected.ruta -Algorithm SHA256).Hash.ToLowerInvariant() -ne $protected.sha256) { throw "Cambió un archivo protegido: $($protected.ruta)" }
}
$removedFiles = @($audit.candidatos | ForEach-Object { $_.archivos } | Where-Object { -not (Test-Path -LiteralPath $_.ruta) })
$removedBytes = ($removedFiles | Measure-Object -Property bytes -Sum).Sum
$cleanupState = if ($failures.Count -eq 0) { 'OK' } else { 'PARCIAL' }
$result = [ordered]@{ estado=$cleanupState; fecha=(Get-Date -Format o); objetivos_eliminados=$deleted.Count; archivos_eliminados=$removedFiles.Count; bytes_retirados=$removedBytes; evidencia_conservada=$audit.resumen.evidencia_a_conservar; archivos_protegidos_verificados=@($audit.conservados).Count; eliminados=$deleted; pendientes=$failures }
$result | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath (Join-Path $audit.carpeta_informe 'resultado.json') -Encoding UTF8
Write-Output ('Limpieza verificada: ' + $removedFiles.Count + ' archivos retirados; ' + @($audit.conservados).Count + ' archivos conservados sin cambios; pendientes: ' + $failures.Count)
if ($failures.Count -gt 0) { exit 1 }
