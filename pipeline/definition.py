"""Build the SageMaker Pipelines definition: train -> evaluate -> gate -> register or fail.

Adapted from the workshop's scripts/pipeline-definition.py. The training,
evaluation and registration steps follow the workshop, except that training
runs as a processing job. The multi-criteria gate,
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


def _processing_output(name, uri):
    return {
        "OutputName": name,
        "S3Output": {
            "S3Uri": uri,
            "LocalPath": f"/opt/ml/processing/{name}",
            "S3UploadMode": "EndOfJob",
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
    # Every run gets its own folder, so an old model file is never overwritten.
    model_prefix = {"Std:Join": {"On": "/", "Values": [
        f"s3://{bucket}/training-output", {"Get": "Execution.PipelineExecutionId"}]}}
    # Reading the output of TrainModel also makes later steps wait for it.
    model_uri = {"Std:Join": {"On": "/", "Values": [
        {"Get": "Steps.TrainModel.ProcessingOutputConfig.Outputs['model'].S3Output.S3Uri"}, "model.tar.gz"]}}
    report_parts = [f"s3://{bucket}/evaluation-output", {"Get": "Execution.PipelineExecutionId"}]
    report_prefix = {"Std:Join": {"On": "/", "Values": report_parts}}
    report_uri = {"Std:Join": {"On": "/", "Values": [*report_parts, "evaluation.json"]}}

    # Training runs as a processing job, not a training job, because a new AWS
    # account has a quota of zero for CPU training jobs. The code and container are
    # the same. The one difference: train.py packs model.tar.gz itself.
    training = {
        "Name": "TrainModel",
        "Type": "Processing",
        "Arguments": {
            "RoleArn": job_role,
            "AppSpecification": {
                "ImageUri": training_image,
                "ContainerEntrypoint": ["python", "/opt/program/train.py"],
            },
            "Environment": {
                "TRIAGE_MODEL_VERSION": version,
                "TRIAGE_DATA_PATH": "/opt/ml/processing/data/requests.csv",
                "TRIAGE_MODEL_DIR": "/tmp/model",
                "TRIAGE_MODEL_ARCHIVE": "/opt/ml/processing/model/model.tar.gz",
            },
            "ProcessingInputs": [_processing_input("data", dataset_uri)],
            "ProcessingResources": {
                "ClusterConfig": {"InstanceCount": 1, "InstanceType": training_type, "VolumeSizeInGB": 10}
            },
            "ProcessingOutputConfig": {"Outputs": [_processing_output("model", model_prefix)]},
            "NetworkConfig": {"EnableNetworkIsolation": True},
            "StoppingCondition": {"MaxRuntimeInSeconds": 900},
        },
    }

    evaluation = {
        "Name": "EvaluateModel",
        "Type": "Processing",
        "DependsOn": ["TrainModel"],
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
            "ProcessingOutputConfig": {"Outputs": [_processing_output("evaluation", report_prefix)]},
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
