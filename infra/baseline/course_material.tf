# --- Slice 3b: administrator-managed course material and retrieval --------------------------------
# Documents (S3) -> Knowledge Base ingestion (chunk, embed with Titan V2) -> S3 Vectors index.
# Everything here is pay per use: no capacity is billed while idle (ADR 0002).

locals {
  slice_3b             = { slice = "3b" }
  documents_bucket     = "study-planner-docs-${local.account_id}-${var.region}"
  vector_bucket        = "study-planner-vectors-${local.account_id}"
  embedding_model_arn  = "arn:aws:bedrock:${var.region}::foundation-model/${var.embedding_model_id}"
  knowledge_base_arns  = "arn:aws:bedrock:${var.region}:${local.account_id}:knowledge-base/*"
  knowledge_base_label = "study-planner-courses"
}

# --- Documents bucket: approved source files and their .metadata.json -----------------------------

resource "aws_s3_bucket" "documents" {
  #checkov:skip=CKV_AWS_144:Cross-region replication doubles storage cost; documents can be re-uploaded (ADR 0002).
  #checkov:skip=CKV_AWS_145:Customer-managed KMS keys cost $1/month each and are banned by ADR 0002; SSE-S3 is used.
  #checkov:skip=CKV_AWS_18:Access logging needs a second bucket and adds cost; single-owner learning account.
  #checkov:skip=CKV2_AWS_62:Ingestion is started explicitly by the administrator, not by S3 events.
  bucket        = local.documents_bucket
  force_destroy = true
  tags          = local.slice_3b
}

resource "aws_s3_bucket_versioning" "documents" {
  bucket = aws_s3_bucket.documents.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "documents" {
  bucket = aws_s3_bucket.documents.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_public_access_block" "documents" {
  bucket                  = aws_s3_bucket.documents.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "documents" {
  bucket = aws_s3_bucket.documents.id
  rule {
    id     = "expire-replaced-documents"
    status = "Enabled"
    filter {}
    noncurrent_version_expiration {
      noncurrent_days = 30
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}

resource "aws_s3_bucket_policy" "documents" {
  bucket = aws_s3_bucket.documents.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "DenyInsecureTransport"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [aws_s3_bucket.documents.arn, "${aws_s3_bucket.documents.arn}/*"]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
    }]
  })
}

# --- Vector store: S3 Vectors (pay per GB stored, written and queried) ---------------------------

resource "aws_s3vectors_vector_bucket" "courses" {
  vector_bucket_name = local.vector_bucket
  force_destroy      = true
  tags               = local.slice_3b
}

resource "aws_s3vectors_index" "courses" {
  vector_bucket_name = aws_s3vectors_vector_bucket.courses.vector_bucket_name
  index_name         = "courses"
  data_type          = "float32"
  dimension          = var.embedding_dimensions
  distance_metric    = "cosine"
  tags               = local.slice_3b

  # Filterable metadata is limited to about 2 KB per vector. The Knowledge Base stores the chunk text
  # and its own metadata under these keys, so they must be non-filterable or ingestion fails.
  metadata_configuration {
    non_filterable_metadata_keys = ["AMAZON_BEDROCK_TEXT", "AMAZON_BEDROCK_METADATA"]
  }
}

# --- Knowledge Base service role: read documents, embed, write and query the index ----------------

resource "aws_iam_role" "knowledge_base" {
  name        = "study-planner-knowledge-base"
  description = "Used by the Bedrock Knowledge Base: read documents, call Titan embeddings, use the index."
  tags        = local.slice_3b
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "bedrock.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = {
        StringEquals = { "aws:SourceAccount" = local.account_id }
        ArnLike      = { "aws:SourceArn" = local.knowledge_base_arns }
      }
    }]
  })
}

resource "aws_iam_role_policy" "knowledge_base" {
  name = "study-planner-knowledge-base"
  role = aws_iam_role.knowledge_base.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "EmbedWithTitanOnly"
        Effect   = "Allow"
        Action   = ["bedrock:InvokeModel"]
        Resource = local.embedding_model_arn
      },
      {
        Sid      = "ListDocuments"
        Effect   = "Allow"
        Action   = ["s3:ListBucket"]
        Resource = aws_s3_bucket.documents.arn
      },
      {
        Sid      = "ReadDocuments"
        Effect   = "Allow"
        Action   = ["s3:GetObject"]
        Resource = "${aws_s3_bucket.documents.arn}/*"
      },
      {
        Sid    = "UseCourseIndex"
        Effect = "Allow"
        Action = [
          "s3vectors:GetIndex",
          "s3vectors:PutVectors",
          "s3vectors:GetVectors",
          "s3vectors:DeleteVectors",
          "s3vectors:QueryVectors",
        ]
        Resource = aws_s3vectors_index.courses.index_arn
      }
    ]
  })
}

# --- Knowledge Base and its S3 data source --------------------------------------------------------

resource "aws_bedrockagent_knowledge_base" "courses" {
  name        = local.knowledge_base_label
  description = "Approved course material per subject, retrieved by the Study Planner."
  role_arn    = aws_iam_role.knowledge_base.arn
  tags        = local.slice_3b

  knowledge_base_configuration {
    type = "VECTOR"
    vector_knowledge_base_configuration {
      embedding_model_arn = local.embedding_model_arn
      embedding_model_configuration {
        bedrock_embedding_model_configuration {
          dimensions          = var.embedding_dimensions
          embedding_data_type = "FLOAT32"
        }
      }
    }
  }

  storage_configuration {
    type = "S3_VECTORS"
    s3_vectors_configuration {
      index_arn = aws_s3vectors_index.courses.index_arn
    }
  }

  depends_on = [aws_iam_role_policy.knowledge_base]
}

resource "aws_bedrockagent_data_source" "documents" {
  name                 = "approved-documents"
  knowledge_base_id    = aws_bedrockagent_knowledge_base.courses.id
  data_deletion_policy = "DELETE"

  data_source_configuration {
    type = "S3"
    s3_configuration {
      bucket_arn = aws_s3_bucket.documents.arn
    }
  }

  vector_ingestion_configuration {
    chunking_configuration {
      chunking_strategy = "FIXED_SIZE"
      fixed_size_chunking_configuration {
        max_tokens         = 300
        overlap_percentage = 20
      }
    }
  }
}

# --- Admin role: upload documents and run ingestion, nothing else ---------------------------------

resource "aws_iam_role" "admin" {
  name                 = "study-planner-admin"
  description          = "Assumed for the Study Planner admin UI: manage documents and ingestion jobs."
  max_session_duration = 3600
  tags                 = local.slice_3b
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { AWS = data.aws_caller_identity.current.arn }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy" "admin" {
  name = "study-planner-admin"
  role = aws_iam_role.admin.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ManageDocuments"
        Effect   = "Allow"
        Action   = ["s3:PutObject", "s3:DeleteObject", "s3:GetObject"]
        Resource = "${aws_s3_bucket.documents.arn}/*"
      },
      {
        Sid      = "ListDocuments"
        Effect   = "Allow"
        Action   = ["s3:ListBucket"]
        Resource = aws_s3_bucket.documents.arn
      },
      {
        Sid      = "RunIngestion"
        Effect   = "Allow"
        Action   = ["bedrock:StartIngestionJob", "bedrock:GetIngestionJob", "bedrock:ListIngestionJobs"]
        Resource = aws_bedrockagent_knowledge_base.courses.arn
      }
    ]
  })
}
