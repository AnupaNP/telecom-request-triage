"""Build the SageMaker Pipelines definition: train -> evaluate -> gate -> register or fail.

Adapted from the workshop's scripts/pipeline-definition.py. The training,
evaluation and registration steps follow the workshop. The multi-criteria gate,
read from gate_criteria.json, replaces the workshop's single billing-recall check.
"""

import argparse
import json
from pathlib import Path

CRITERIA_FILE = Path(__file__).with_name("gate_criteria.json")


def load_criteria():
    return json.loads(CRITERIA_FILE.read_text(encoding="utf-8"))


def _processing_input(name, uri):
    return {
        "InputName": name,
        "S3Input": {
            "S3Uri": uri,
            "LocalPath": f"/opt/ml/processing/{name}",
            "S3DataType": "S3Prefix",
            "S3InputMode": "File",
            "S3DataDistributionType": "FullyReplicated",
        },
    }


def _gate_condition(criterion):
    """metric in evaluation.json >= pipeline parameter"""
    return {
        "Type": "GreaterThanOrEqualTo",
        "LeftValue": {"Std:JsonGet": {
            "PropertyFile": {"Get": "Steps.EvaluateModel.PropertyFiles.EvaluationReport"},
            "Path": criterion["metric"],
        }},
        "RightValue": {"Get": f"Parameters.{criterion['parameter']}"},
    }


def build_definition(*, bucket, dataset_uri, training_image, serving_image, job_role, package_group,
                     version, training_type, evaluation_type, serving_type):
    criteria = load_criteria()
    model_uri = {"Get": "Steps.TrainModel.ModelArtifacts.S3ModelArtifacts"}
    report_parts = [f"s3://{bucket}/evaluation-output", {"Get": "Execution.PipelineExecutionId"}]
    report_prefix = {"Std:Join": {"On": "/", "Values": report_parts}}
    report_uri = {"Std:Join": {"On": "/", "Values": [*report_parts, "evaluation.json"]}}

    training = {
        "Name": "TrainModel",
        "Type": "Training",
        "Arguments": {
            "RoleArn": job_role,
            "AlgorithmSpecification": {"TrainingImage": training_image, "TrainingInputMode": "File"},
            "InputDataConfig": [{
                "ChannelName": "train",
                "DataSource": {"S3DataSource": {
                    "S3DataType": "S3Prefix",
                    "S3Uri": dataset_uri,
                    "S3DataDistributionType": "FullyReplicated",
                }},
            }],
            "OutputDataConfig": {"S3OutputPath": f"s3://{bucket}/training-output"},
            "ResourceConfig": {"InstanceType": training_type, "InstanceCount": 1, "VolumeSizeInGB": 10},
            "StoppingCondition": {"MaxRuntimeInSeconds": 900},
            "Environment": {"TRIAGE_MODEL_VERSION": version},
            "EnableNetworkIsolation": True,
        },
    }

    evaluation = {
        "Name": "EvaluateModel",
        "Type": "Processing",
        "PropertyFiles": [{
            "PropertyFileName": "EvaluationReport",
            "OutputName": "evaluation",
            "FilePath": "evaluation.json",
        }],
        "Arguments": {
            "RoleArn": job_role,
            "AppSpecification": {
                "ImageUri": training_image,
                "ContainerEntrypoint": ["python", "/opt/program/evaluate.py"],
                "ContainerArguments": [
                    "--model", "/opt/ml/processing/model/model.tar.gz",
                    "--data", "/opt/ml/processing/data/requests.csv",
                    "--report", "/opt/ml/processing/evaluation/evaluation.json",
                ],
            },
            "ProcessingInputs": [_processing_input("model", model_uri), _processing_input("data", dataset_uri)],
            "ProcessingResources": {
                "ClusterConfig": {"InstanceCount": 1, "InstanceType": evaluation_type, "VolumeSizeInGB": 10}
            },
            "ProcessingOutputConfig": {"Outputs": [{
                "OutputName": "evaluation",
                "S3Output": {
                    "S3Uri": report_prefix,
                    "LocalPath": "/opt/ml/processing/evaluation",
                    "S3UploadMode": "EndOfJob",
                },
            }]},
            "NetworkConfig": {"EnableNetworkIsolation": True},
            "StoppingCondition": {"MaxRuntimeInSeconds": 900},
        },
    }

    register = {
        "Name": "RegisterCandidate",
        "Type": "RegisterModel",
        "Arguments": {
            "ModelPackageGroupName": package_group,
            "ModelPackageDescription": f"Telecom request classifier {version}",
            # A person must approve before anything can be deployed.
            "ModelApprovalStatus": "PendingManualApproval",
            "SkipModelValidation": "All",
            "CustomerMetadataProperties": {"ReleaseVersion": version},
            "InferenceSpecification": {
                "Containers": [{"Image": serving_image, "ModelDataUrl": model_uri}],
                "SupportedContentTypes": ["application/json"],
                "SupportedResponseMIMETypes": ["application/json"],
                "SupportedRealtimeInferenceInstanceTypes": [serving_type],
            },
            "ModelMetrics": {"ModelQuality": {
                "Statistics": {"ContentType": "application/json", "S3Uri": report_uri},
            }},
        },
    }

    gate = {
        "Name": "CheckReleaseCriteria",
        "Type": "Condition",
        "Arguments": {
            "Conditions": [_gate_condition(c) for c in criteria],  # every one must be true
            "IfSteps": [register],
            "ElseSteps": [{
                "Name": "RejectBelowThreshold",
                "Type": "Fail",
                "Arguments": {
                    "ErrorMessage": "Model rejected: at least one release criterion was not met. "
                                    "See evaluation.json for this run."
                },
            }],
        },
    }

    return {
        "Version": "2020-12-01",
        "Parameters": [{
            "Name": c["parameter"],
            "Type": c["type"],
            "DefaultValue": c["minimum"],
        } for c in criteria],
        "Steps": [training, evaluation, gate],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("bucket", "dataset-uri", "training-image", "serving-image", "job-role", "package-group",
                 "version", "training-type", "evaluation-type", "serving-type"):
        parser.add_argument(f"--{name}", required=True)
    print(json.dumps(build_definition(**vars(parser.parse_args())), indent=2))


if __name__ == "__main__":
    main()
