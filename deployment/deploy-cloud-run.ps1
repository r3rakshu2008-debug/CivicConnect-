param(
    [Parameter(Mandatory = $true)]
    [string] $ProjectId,
    [string] $Region = "asia-south1",
    [Parameter(Mandatory = $true)]
    [string] $RuntimeServiceAccount,
    [Parameter(Mandatory = $true)]
    [string] $FirebaseStorageBucket,
    [Parameter(Mandatory = $true)]
    [string] $FirebaseWebApiKey,
    [Parameter(Mandatory = $true)]
    [string] $FirebaseAuthDomain,
    [Parameter(Mandatory = $true)]
    [string] $FirebaseAppId,
    [string] $FirebaseMessagingSenderId = "",
    [string] $FlaskSecretName = "civicconnect-flask-secret",
    [string] $RateLimitUriSecretName = "civicconnect-rate-limit-uri"
)

$ErrorActionPreference = "Stop"

if (-not (Get-Command gcloud -ErrorAction SilentlyContinue)) {
    throw "Google Cloud CLI is required. Install it and run 'gcloud auth login'."
}
if (-not (Test-Path "Dockerfile") -or -not (Test-Path ".gcloudignore")) {
    throw "Run this script from the CivicConnect project root."
}
$environment = @(
    "DEMO_MODE=false"
    "FIREBASE_PROJECT_ID=$ProjectId"
    "FIREBASE_STORAGE_BUCKET=$FirebaseStorageBucket"
    "FIREBASE_WEB_API_KEY=$FirebaseWebApiKey"
    "FIREBASE_AUTH_DOMAIN=$FirebaseAuthDomain"
    "FIREBASE_APP_ID=$FirebaseAppId"
)
if ($FirebaseMessagingSenderId) {
    $environment += "FIREBASE_MESSAGING_SENDER_ID=$FirebaseMessagingSenderId"
}
$secretBindings = "FLASK_SECRET=$($FlaskSecretName):latest,RATELIMIT_STORAGE_URI=$($RateLimitUriSecretName):latest"

$arguments = @(
    "run", "deploy", "civicconnect",
    "--source", ".",
    "--project", $ProjectId,
    "--region", $Region,
    "--platform", "managed",
    "--service-account", $RuntimeServiceAccount,
    "--port", "8080",
    "--memory", "1Gi",
    "--cpu", "1",
    "--max", "5",
    "--allow-unauthenticated",
    "--set-env-vars", ($environment -join ","),
    "--set-secrets", $secretBindings
)

& gcloud @arguments
if ($LASTEXITCODE -ne 0) {
    throw "Cloud Run deployment failed. Review the gcloud output; no secrets were written to the source."
}
