# Waits up to 3 min for a github_pat_ value on the clipboard, tests it against GitHub, then stores it as GH_TOKEN.
$t = ""
for ($i = 0; $i -lt 90; $i++) {
  $c = (Get-Clipboard -Raw)
  if ($c) { $c = $c.Trim() }
  if ($c -and $c.StartsWith("github_pat_")) { $t = $c; break }
  if ($i -eq 0) { Write-Host "WAITING... copy the token on GitHub now (Ctrl+C). 3 minutes." }
  Start-Sleep -Seconds 2
}
if (-not $t) { Write-Host "FAILED: no token on clipboard"; exit 1 }
Write-Host ("Token found, length " + $t.Length)
$h = @{ Authorization = "Bearer $t"; Accept = "application/vnd.github+json"; "User-Agent" = "t" }
try {
  Invoke-RestMethod -Method Post -Headers $h -Uri "https://api.github.com/repos/nickkim931215/togedog-channel/actions/workflows/reels.yml/dispatches" -Body '{"ref":"main","inputs":{"dry_run":"true"}}' | Out-Null
  Write-Host "GitHub test call OK"
} catch { Write-Host ("GitHub rejected: " + $_.Exception.Message); exit 2 }
$t | npx wrangler secret put GH_TOKEN --name togedog-reels-trigger
