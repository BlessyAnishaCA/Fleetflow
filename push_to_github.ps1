# Usage:  .\push_to_github.ps1 https://github.com/YOUR-USERNAME/fleetflow.git
param([Parameter(Mandatory=$true)][string]$RepoUrl)
git init
git add .
git commit -m "FleetFlow: Milestone 1 and 2"
git branch -M main
git remote add origin $RepoUrl
git push -u origin main
