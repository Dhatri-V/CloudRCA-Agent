#!/usr/bin/env bash
# Build the three service images inside AWS (CodeBuild) and roll out the stack with Terraform.
# Only a small source zip is uploaded, so this works on slow connections.
# Usage (from anywhere):  AWS_PROFILE=cloudrca-deploy deployment/deploy.sh
#   or, with an `aws login` session:  deployment/deploy.sh --login cloudrca-login
#   (--login: the aws CLI calls use exported session credentials, and Terraform uses a temporary
#    credential_process profile so it can renew the short-lived credentials during a long apply)
# Terraform shows its plan and asks before creating or changing anything.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
repo_root="$(cd "$here/.." && pwd)"
login_profile=""
# Login sessions hand out short-lived credentials, so load them again during and after the long image build.
refresh_credentials() {
  [ -n "$login_profile" ] || return 0
  local exported
  exported="$(aws configure export-credentials --profile "$login_profile" --format env)" \
    || { echo "AWS sign-in expired; run: aws login --profile $login_profile"; exit 1; }
  eval "$exported"
}
tf_env=()
if [ "${1:-}" = "--login" ]; then
  login_profile="${2:?name the aws login profile}"
  unset AWS_PROFILE
  real_config="${AWS_CONFIG_FILE:-$HOME/.aws/config}"
  tf_config="$(mktemp)"
  trap 'rm -f "$tf_config"' EXIT
  # Terraform cannot read login profiles, so give it one that asks the aws CLI for fresh credentials on demand.
  printf '[profile cloudrca-renewing]\ncredential_process = env AWS_CONFIG_FILE=%s aws configure export-credentials --profile %s --format process\n' \
    "$real_config" "$login_profile" > "$tf_config"
  profile="cloudrca-renewing"
  # Exported session keys would win over the profile, so hide them from Terraform.
  tf_env=(-u AWS_ACCESS_KEY_ID -u AWS_SECRET_ACCESS_KEY -u AWS_SESSION_TOKEN -u AWS_CREDENTIAL_EXPIRATION "AWS_CONFIG_FILE=$tf_config")
  refresh_credentials
else
  profile="${AWS_PROFILE:-cloudrca-deploy}"
fi
tf() { env ${tf_env[@]+"${tf_env[@]}"} terraform "$@"; }
export AWS_REGION="${AWS_REGION:-ap-southeast-2}"
aws_profile=(); [ -z "$login_profile" ] && aws_profile=(--profile "$profile")
tag="$(git -C "$repo_root" rev-parse --short HEAD)"
tf_vars=(-var "aws_profile=$profile" -var "image_tag=$tag")

cd "$here/terraform"
tf init -input=false
echo "Step 1/4: create the image repositories and the CodeBuild project"
tf apply "${tf_vars[@]}" \
  -target=aws_ecr_repository.service -target=aws_codebuild_project.images \
  -target=aws_s3_bucket_public_access_block.build_source -target=aws_s3_bucket_lifecycle_configuration.build_source

region="$(tf output -raw region 2>/dev/null || echo "${AWS_REGION:-ap-southeast-2}")"
bucket="$(tf state show -no-color aws_s3_bucket.build_source | awk -F'"' '/^ *bucket  *=/{print $2; exit}')"

echo "Step 2/4: upload the source zip"
zip_file="$(mktemp -d)/source.zip"
git -C "$repo_root" ls-files -co --exclude-standard -- pyproject.toml uv.lock README.md src backend/src config \
  streamlit_app.py .streamlit deployment/Dockerfile .dockerignore | (cd "$repo_root" && zip -q "$zip_file" -@)
aws s3 cp "$zip_file" "s3://$bucket/source.zip" ${aws_profile[@]+"${aws_profile[@]}"} --region "$region" --only-show-errors

echo "Step 3/4: build and push images in CodeBuild (tag $tag)"
build_id="$(aws codebuild start-build --project-name cloudrca-images ${aws_profile[@]+"${aws_profile[@]}"} --region "$region" \
  --environment-variables-override "name=IMAGE_TAG,value=$tag" --query build.id --output text)"
while true; do
  refresh_credentials
  status="$(aws codebuild batch-get-builds --ids "$build_id" ${aws_profile[@]+"${aws_profile[@]}"} --region "$region" --query 'builds[0].buildStatus' --output text)"
  [ "$status" != "IN_PROGRESS" ] && break
  sleep 20
done
[ "$status" = "SUCCEEDED" ] || { echo "Image build $build_id ended with $status; see /codebuild/cloudrca-images logs"; exit 1; }

echo "Step 4/4: create or update everything else"
tf apply "${tf_vars[@]}"
url="$(tf output -raw app_url)"
echo "Console:   $url/ui/"
echo "Dashboard: $url"
