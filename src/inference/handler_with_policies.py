"""SageMaker inference handler with runtime policy enforcement.

This module implements the SageMaker inference endpoint handler with integrated
runtime policy validation for security, compliance, and cost control.
"""

from __future__ import annotations

import json
import logging
import os
import uuid
import time
import asyncio
from typing import Any, Dict, Optional
from datetime import datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from transformers import AutoTokenizer, AutoModelForSequenceClassification
import torch

from .schema import ThreatClassificationRequest, ThreatClassificationResponse
from .runtime_policies import RuntimePolicyEnforcer, RequestContext

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class ThreatClassificationHandler:
    """SageMaker inference handler with runtime policy enforcement."""
    
    def __init__(self):
        """Initialize the handler with model and policy enforcement."""
        self.model = None
        self.tokenizer = None
        self.label_encoder = None
        self.loaded = False
        
        # Initialize runtime policy enforcement
        self.policy_enforcer = RuntimePolicyEnforcer()
        
        # Performance tracking
        self.request_count = 0
        self.total_inference_time = 0.0
        
        logger.info("ThreatClassificationHandler initialized with policy enforcement")
    
    def load_model(self):
        """Load the model, tokenizer, and label encoder."""
        try:
            model_dir = os.environ.get('SM_MODEL_DIR', '/opt/ml/model')
            logger.info("Loading model from %s", model_dir)
            
            # Load the fine-tuned model and tokenizer
            model_path = Path(model_dir) / "model"
            if model_path.exists():
                self.model = AutoModelForSequenceClassification.from_pretrained(str(model_path))
                self.tokenizer = AutoTokenizer.from_pretrained(str(model_path))
                logger.info("Loaded transformers model from %s", model_path)
            else:
                # Fallback to joblib model
                model_file = Path(model_dir) / "model.joblib"
                if model_file.exists():
                    self.model = joblib.load(model_file)
                    # Use a default tokenizer for text processing
                    self.tokenizer = None
                    logger.info("Loaded joblib model from %s", model_file)
                else:
                    raise FileNotFoundError(f"No model found in {model_dir}")
            
            # Load label encoder
            label_encoder_path = Path(model_dir) / "label_encoder.joblib"
            if label_encoder_path.exists():
                self.label_encoder = joblib.load(label_encoder_path)
                logger.info("Loaded label encoder with classes: %s", 
                           list(self.label_encoder.classes_))
            else:
                # Create default label encoder for demo
                from sklearn.preprocessing import LabelEncoder
                self.label_encoder = LabelEncoder()
                self.label_encoder.classes_ = np.array(['benign', 'suspicious', 'malicious'])
                logger.warning("Using default label encoder")
            
            self.loaded = True
            logger.info("Model loading completed successfully")
            
        except Exception as e:
            logger.error("Error loading model: %s", str(e))
            raise
    
    def predict(self, payload: str, headers: Optional[Dict[str, str]] = None) -> str:
        """Process inference request with runtime policy validation.
        
        Args:
            payload: JSON string containing the inference request
            headers: Optional request headers
            
        Returns:
            JSON string containing the inference response
            
        Raises:
            ValueError: If payload validation fails
            RuntimeError: If policy enforcement blocks the request
        """
        start_time = time.time()
        request_id = str(uuid.uuid4())
        
        try:
            # Convert payload to bytes for policy validation
            payload_bytes = payload.encode('utf-8')
            
            # Create request context
            context = RequestContext(
                request_id=request_id,
                payload_size=len(payload_bytes),
                endpoint_name=os.getenv('SAGEMAKER_ENDPOINT_NAME', 'threat-classifier'),
                timestamp=datetime.utcnow()
            )
            
            # Run runtime policy validation asynchronously
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                should_allow, violations = loop.run_until_complete(
                    self.policy_enforcer.enforce_policies(payload_bytes, context)
                )
            finally:
                loop.close()
            
            # Handle policy violations
            if not should_allow:
                error_details = {
                    "request_id": request_id,
                    "violations": [
                        {
                            "policy": v.policy_name,
                            "type": v.violation_type,
                            "message": v.message,
                            "severity": v.severity
                        } for v in violations
                    ],
                    "blocked_at": datetime.utcnow().isoformat()
                }
                logger.error("Request %s blocked by runtime policies: %s", 
                           request_id, error_details)
                raise RuntimeError(f"Request blocked by runtime policies: {len(violations)} violations")
            
            # Log warnings for non-blocking violations
            if violations:
                warning_violations = [v for v in violations if v.severity in ["WARNING", "INFO"]]
                if warning_violations:
                    logger.warning("Request %s has %d policy warnings", 
                                 request_id, len(warning_violations))
            
            # Proceed with normal inference
            return self._process_inference(payload, request_id, start_time)
            
        except Exception as e:
            logger.error("Error processing request %s: %s", request_id, str(e))
            raise
    
    def _process_inference(self, payload: str, request_id: str, start_time: float) -> str:
        """Process the actual ML inference after policy validation.
        
        Args:
            payload: JSON string containing the inference request
            request_id: Unique request identifier
            start_time: Request start timestamp
            
        Returns:
            JSON string containing the inference response
        """
        try:
            # Ensure model is loaded
            if not self.loaded:
                self.load_model()
            
            # Parse and validate request
            try:
                request_data = json.loads(payload)
                request = ThreatClassificationRequest(**request_data)
            except json.JSONDecodeError as e:
                raise ValueError(f"Invalid JSON payload: {str(e)}")
            except Exception as e:
                raise ValueError(f"Invalid request format: {str(e)}")
            
            # Process the text input
            text_input = request.text
            if not text_input or not text_input.strip():
                raise ValueError("Text input cannot be empty")
            
            # Run inference based on model type
            inference_start = time.time()
            
            if self.tokenizer is not None:
                # Transformers model inference
                predicted_label, confidence = self._predict_with_transformers(text_input)
            else:
                # Scikit-learn model inference
                predicted_label, confidence = self._predict_with_sklearn(text_input)
            
            inference_time = time.time() - inference_start
            total_time = time.time() - start_time
            
            # Update performance metrics
            self.request_count += 1
            self.total_inference_time += inference_time
            
            # Create response
            response = ThreatClassificationResponse(
                predicted_class=predicted_label,
                confidence=confidence,
                request_id=request_id,
                processing_time_ms=round(total_time * 1000, 2),
                model_version=getattr(getattr(self.model, 'config', None), 'model_version', '1.0')
            )
            
            logger.info(
                "Request %s completed: class=%s, confidence=%.3f, time=%.2fms",
                request_id, predicted_label, confidence, total_time * 1000
            )
            
            return response.model_dump_json()
            
        except Exception as e:
            logger.error("Inference error for request %s: %s", request_id, str(e))
            raise
    
    def _predict_with_transformers(self, text_input: str) -> tuple[str, float]:
        """Run inference with transformers model."""
        # Tokenize input
        inputs = self.tokenizer(
            text_input,
            max_length=512,
            truncation=True,
            padding=True,
            return_tensors="pt"
        )
        
        # Run inference
        with torch.no_grad():
            outputs = self.model(**inputs)
            predictions = torch.nn.functional.softmax(outputs.logits, dim=-1)
        
        # Get predicted class and confidence
        predicted_class_idx = torch.argmax(predictions, dim=-1).item()
        confidence = float(predictions[0][predicted_class_idx])
        
        # Convert to label
        predicted_label = self.label_encoder.inverse_transform([predicted_class_idx])[0]
        
        return predicted_label, confidence
    
    def _predict_with_sklearn(self, text_input: str) -> tuple[str, float]:
        """Run inference with scikit-learn model."""
        # Simple text vectorization for demo
        # In production, this would use the same vectorizer as training
        text_features = np.array([[len(text_input), text_input.count(' ')]])
        
        # Get prediction probabilities
        if hasattr(self.model, 'predict_proba'):
            probabilities = self.model.predict_proba(text_features)[0]
            predicted_class_idx = np.argmax(probabilities)
            confidence = float(probabilities[predicted_class_idx])
        else:
            # Fallback for models without predict_proba
            predicted_class_idx = self.model.predict(text_features)[0]
            confidence = 0.8  # Default confidence
        
        # Convert to label
        predicted_label = self.label_encoder.inverse_transform([predicted_class_idx])[0]
        
        return predicted_label, confidence
    
    def get_health_status(self) -> Dict[str, Any]:
        """Get handler health status for monitoring."""
        avg_inference_time = (
            self.total_inference_time / self.request_count 
            if self.request_count > 0 else 0.0
        )
        
        return {
            "status": "healthy" if self.loaded else "not_ready",
            "model_loaded": self.loaded,
            "total_requests": self.request_count,
            "average_inference_time_ms": round(avg_inference_time * 1000, 2),
            "policy_enforcement_enabled": True,
            "enforcement_mode": self.policy_enforcer.enforcement_mode
        }


# Global handler instance for SageMaker
_handler = None


def model_fn(model_dir: str) -> ThreatClassificationHandler:
    """Load model for SageMaker.
    
    Args:
        model_dir: Directory containing the model artifacts
        
    Returns:
        Initialized handler instance
    """
    global _handler
    
    if _handler is None:
        os.environ['SM_MODEL_DIR'] = model_dir
        _handler = ThreatClassificationHandler()
        _handler.load_model()
    
    return _handler


def input_fn(request_body: str, content_type: str = 'application/json') -> str:
    """Parse input for SageMaker.
    
    Args:
        request_body: Raw request body
        content_type: Content type of the request
        
    Returns:
        Parsed input
    """
    if content_type != 'application/json':
        raise ValueError(f"Unsupported content type: {content_type}")
    
    return request_body


def predict_fn(input_data: str, model: ThreatClassificationHandler) -> str:
    """Run prediction for SageMaker.
    
    Args:
        input_data: Parsed input data
        model: Model handler instance
        
    Returns:
        Prediction result
    """
    return model.predict(input_data)


def output_fn(prediction: str, accept: str = 'application/json') -> str:
    """Format output for SageMaker.
    
    Args:
        prediction: Model prediction
        accept: Accepted content type
        
    Returns:
        Formatted output
    """
    if accept != 'application/json':
        raise ValueError(f"Unsupported accept type: {accept}")
    
    return prediction