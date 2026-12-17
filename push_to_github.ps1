# Usage:  .\push_to_github.ps1 https://github.com/YOUR-USERNAME/fleetflow.git "commit message"
param([Parameter(Mandatory=$true)][string]$RepoUrl, [string]$Message = "Update FleetFlow")
git init
git add -A
git commit -m $Message
git branch -M main
git remote remove origin 2>$null
git remote add origin $RepoUrl
git push -u origin main
