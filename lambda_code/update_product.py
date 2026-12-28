import json

import products_db
from product_schema import ProductInput, ProductUpdate
from pydantic import ValidationError
from response_utils import create_error_response, create_success_response


def handler(event, context):
    product_id = (event.get("pathParameters") or {}).get("id")
    if not product_id:
        return create_error_response(400, "Product id is required")

    body = event.get("body") or ""
    try:
        raw_data = json.loads(body)

        if not isinstance(raw_data, dict):
            return create_error_response(400, "Request body must be a JSON object")

        if "id" in raw_data:
            return create_error_response(400, "Product id is not allowed in the body")

        expected_version = raw_data.pop("version", None)
        if type(expected_version) is not int or expected_version < 0:
            return create_error_response(
                400, "A non-negative integer version is required"
            )
        
        if event.get("httpMethod") == "PATCH":
            product_input = ProductUpdate.model_validate(raw_data)
            validated_data = product_input.model_dump(exclude_unset=True)
        else:
            product_input = ProductInput.model_validate(raw_data)
            validated_data = product_input.model_dump()
        
        # Extract user ARN from request context
        user_arn = (
            event.get("requestContext", {})
            .get("identity", {})
            .get("userArn", "unknown")
        )

        updated = products_db.update_product_with_version(
            product_id, validated_data, user_arn, expected_version
        )
        return create_success_response(200, updated)

    except json.JSONDecodeError as error:
        return create_error_response(400, f"Invalid JSON: {error}")
    except ValidationError as error:
        error_messages = [
            f"{'.'.join(str(part) for part in issue['loc'])}: {issue['msg']}"
            for issue in error.errors()
        ]
        return create_error_response(
            400, f"Validation failed: {', '.join(error_messages)}"
        )
    except products_db.ProductNotFoundError as error:
        return create_error_response(404, str(error))
    except products_db.ProductVersionConflictError as error:
        return create_error_response(409, str(error))
    except Exception as error:
        print(f"Unexpected error: {error}")
        return create_error_response(500, "Internal server error")