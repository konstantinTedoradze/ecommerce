import json

import products_db
from product_schema import ProductInput
from pydantic import ValidationError
from response_utils import create_error_response, create_success_response


def handler(event, context):
    body = event.get("body") or ""
    try:
        # Parse JSON body
        raw_data = json.loads(body)

        if not isinstance(raw_data, dict):
            return create_error_response(400, "Request body must be a JSON object")
        
        # Prevent clients from specifying their own ID
        if "id" in raw_data:
            return create_error_response(400, "Product id is not allowed")

        product_input = ProductInput.model_validate(raw_data)
        validated_data = product_input.model_dump()
        user_arn = (
            event.get("requestContext", {})
            .get("identity", {})
            .get("userArn", "unknown")
        )

        inserted = products_db.insert_product(validated_data, user_arn)
        return create_success_response(201, inserted)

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
    except products_db.ProductConflictError as error:
        return create_error_response(409, str(error))
    except Exception as error:
        print(f"Unexpected error: {error}")
        return create_error_response(500, "Internal server error")