# products_db.py - Database operations
import boto3
import boto3.dynamodb.conditions
import uuid
from decimal import Decimal
from datetime import datetime, timezone
from botocore.exceptions import ClientError

table = boto3.resource('dynamodb').Table('Products')


class ProductConflictError(ValueError):
    pass


class ProductNotFoundError(Exception):
    pass


class ProductVersionConflictError(Exception):
    pass


def _include_legacy_version(item):
    if item is not None:
        item.setdefault('version', 0)
    return item


def get_product(product_id):
    """Retrieve a single product by ID."""
    item = table.get_item(Key={'id': product_id}).get('Item')
    return _include_legacy_version(item)


def insert_product(item, user_arn='unknown'):
    """Insert a product without overwriting an existing ID."""
    item = dict(item)
    item.setdefault('id', str(uuid.uuid4()))
    timestamp = datetime.now(timezone.utc).isoformat()
    item.update({
        'created_at': timestamp,
        'created_by': user_arn,
        'updated_at': timestamp,
        'updated_by': user_arn,
        'version': 1,
    })

    try:
        table.put_item(
            Item=item,
            ConditionExpression='attribute_not_exists(id)',
        )
        return item
    except ClientError as error:
        if error.response.get('Error', {}).get('Code') == 'ConditionalCheckFailedException':
            raise ProductConflictError(
                f"Product with id {item['id']} already exists"
            ) from error
        raise


def update_product_with_version(product_id, fields, user_arn, expected_version):
    """Update supplied fields only if the stored version still matches."""
    allowed_fields = {'category', 'title', 'description', 'price'}
    if not fields or not set(fields).issubset(allowed_fields):
        raise ValueError('Provide one or more valid product fields to update')
    if type(expected_version) is not int or expected_version < 0:
        raise ValueError('Expected version must be a non-negative integer')

    timestamp = datetime.now(timezone.utc).isoformat()
    updates = dict(fields)
    updates['updated_at'] = timestamp
    updates['updated_by'] = user_arn

    expression_attribute_names = {'#id': 'id', '#version': 'version'}
    expression_attribute_values = {
        ':new_version': expected_version + 1,
    }
    if expected_version == 0:
        condition_expression = 'attribute_exists(#id) AND attribute_not_exists(#version)'
    else:
        condition_expression = 'attribute_exists(#id) AND #version = :expected_version'
        expression_attribute_values[':expected_version'] = expected_version
    assignments = []

    for index, (field, value) in enumerate(updates.items()):
        name_placeholder = f'#field{index}'
        value_placeholder = f':value{index}'
        expression_attribute_names[name_placeholder] = field
        expression_attribute_values[value_placeholder] = (
            Decimal(str(value)) if field == 'price' else value
        )
        assignments.append(f'{name_placeholder} = {value_placeholder}')

    assignments.append('#version = :new_version')

    try:
        result = table.update_item(
            Key={'id': product_id},
            UpdateExpression='SET ' + ', '.join(assignments),
            ExpressionAttributeNames=expression_attribute_names,
            ExpressionAttributeValues=expression_attribute_values,
            ConditionExpression=condition_expression,
            ReturnValues='ALL_NEW',
        )
        return _include_legacy_version(result['Attributes'])
    except ClientError as error:
        if error.response.get('Error', {}).get('Code') == 'ConditionalCheckFailedException':
            existing_item = table.get_item(
                Key={'id': product_id},
                ProjectionExpression='#id',
                ExpressionAttributeNames={'#id': 'id'},
            ).get('Item')
            if not existing_item:
                raise ProductNotFoundError(
                    f"Product with id {product_id} was not found"
                ) from error
            raise ProductVersionConflictError(
                'Product was modified by another user. Please refresh and try again.'
            ) from error
        raise


def get_all_products():
    """Retrieve all products from the table."""
    return [_include_legacy_version(item) for item in table.scan()['Items']]


def get_products_by_category(category):
    """Query products by category using GSI."""
    products = table.query(
        IndexName='category-index',
        KeyConditionExpression=boto3.dynamodb.conditions.Key('category').eq(category),
    ).get('Items')
    return [_include_legacy_version(item) for item in products or []]