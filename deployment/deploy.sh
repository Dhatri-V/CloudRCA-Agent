#!/usr/bin/env bash
# Build the three service images, push them to ECR, and roll out the stack with Terraform.
# Usage (from anywhere):  JCODE_SHA256=<sha> AWS_PROFILE=cloudrca-deploy deployment/deploy.sh
# Terraform shows its plan and asks before creating or changing anything.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
repo_root="$(cd "$here/.." && pwd)"
profile="${AWS_PROFILE:-cloudrca-deploy}"
: "${JCODE_SHA256:?Set JCODE_SHA256 to the jcode-linux-aarch64.tar.gz checksum from the JCode release SHA256SUMS}"
tag="$(git -C "$repo_root" rev-parse --short HEAD)"

cd "$here/terraform"
terraform init -input=false
echo "Step 1/3: create the image repositories"
terraform apply -target=aws_ecr_repository.service -var "aws_profile=$profile" -var "image_tag=$tag"

repos="$(terraform output -json ecr_repositories)"
api_repo="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1])["api"])' "$repos")"
registry="${api_repo%%/*}"
region="$(echo "$registry" | cut -d. -f4)"
aws ecr get-login-password --region "$region" --profile "$profile" | docker login --username AWS --password-stdin "$registry"

echo "Step 2/3: build and push images (tag $tag)"
for service in api worker dashboard; do
  repo="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1])[sys.argv[2]])' "$repos" "$service")"
  docker build --platform linux/arm64 -f "$repo_root/deployment/Dockerfile" --target "$service" \
    --build-arg "JCODE_SHA256=$JCODE_SHA256" -t "$repo:$tag" "$repo_root"
  docker push "$repo:$tag"
done

echo "Step 3/3: create or update everything else"
terraform apply -var "aws_profile=$profile" -var "image_tag=$tag"
echo "Dashboard: $(terraform output -raw app_url)"
