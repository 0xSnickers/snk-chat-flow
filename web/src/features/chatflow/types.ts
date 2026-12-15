export type ImportState =
  | 'CREATED'
  | 'RECEIVING'
  | 'STORED'
  | 'VALIDATING'
  | 'PARSING'
  | 'REVIEW_REQUIRED'
  | 'COMMITTED'
  | 'FAILED'
  | 'PARTIAL'
  | 'CANCELLED';

export type AnalysisTemplateType =
  | 'daily_brief'
  | 'highlights'
  | 'todos'
  | 'resources'
  | 'custom';

export interface SystemStatus {
  product: string;
  version: string;
  p0GateStatus: string;
  receiver: {
    alias: string;
    localsendPort: number;
    inboxReady: boolean;
    publicUploadEnabled: boolean;
  };
  ai: {
    provider: string;
    modelName: string;
    cloudKeyConfigured: boolean;
  };
  limits: {
    maxZipBytes: number;
    maxUncompressedBytes: number;
    maxEntries: number;
    maxDepth: number;
    maxCompressionRatio: number;
  };
}

export interface InspectionCheck {
  name: string;
  passed: boolean;
  detail: string;
}

export interface InspectedEntry {
  path: string;
  depth: number;
  isDir: boolean;
  compressedBytes: number;
  uncompressedBytes: number;
  crc32: string;
  isNestedZip: boolean;
  encoding: string | null;
  contentPreview: string | null;
}

export interface ParsedMessage {
  id?: string;
  artifactId?: string;
  conversationId?: string | null;
  conversationTitle: string | null;
  senderName: string | null;
  senderExternalId: string | null;
  timestamp: string | null;
  rawTime: string | null;
  timePrecision: 'second' | 'minute' | 'day' | 'unknown';
  type: string;
  content: string;
  sourceMessageId: string | null;
  parentNodeId: string | null;
  sourceArtifactId?: string;
  sourcePath: string;
  sourceOrdinal: number;
  attachmentIds: string[];
  warnings: string[];
  isDuplicateCandidate?: boolean;
}

export interface DiagnosticReport {
  inspection: {
    filename: string;
    sizeBytes: number;
    sha256: string;
    mimeType: string;
    detectedKind: 'zip' | 'text' | 'json' | 'unknown';
    encoding: string | null;
    safe: boolean;
    checks: InspectionCheck[];
    warnings: string[];
    totalEntries: number;
    totalUncompressedBytes: number;
    maxDepthSeen: number;
    entries: InspectedEntry[];
    entriesTruncated: boolean;
  };
  parser: {
    adapter?: string;
    isSyntheticAdapter?: boolean;
    note?: string;
    textUnitCount?: number;
  };
  warnings: Array<{ code?: string; message: string }>;
  parsedCount: number;
  sampleMessages: ParsedMessage[];
  p0Notice: string;
}

export interface ImportFileItem {
  id: string;
  artifactId: string;
  sha256: string;
  originalFilename: string;
  mimeType: string;
  sizeBytes: number;
  sourceChannel: 'h5_upload' | 'inbox_watcher';
  status: string;
  messageCount: number;
  warnings: Array<{ code?: string; message: string }>;
  createdAt: string;
}

export interface ImportSession {
  id: string;
  title: string;
  state: ImportState;
  parserVersion: string;
  totalFiles: number;
  processedMessages: number;
  duplicateCandidates: number;
  warnings: Array<{ code?: string; message: string }>;
  errorMessage: string;
  committedAt: string | null;
  createdAt: string;
  updatedAt: string;
  files?: ImportFileItem[];
}

export interface PageResult<T> {
  items: T[];
  pagination: {
    page: number;
    limit: number;
    total: number;
    totalPages: number;
  };
}

export interface ImportPreview {
  session: ImportSession;
  adapter: {
    adapter?: string;
    isSyntheticAdapter?: boolean;
    note?: string;
  };
  detectedConversations: string[];
  dateRange: {
    from: string | null;
    to: string | null;
  };
  messages: PageResult<ParsedMessage>;
}

export interface CommitResult {
  importId: string;
  state: ImportState;
  conversationId?: string;
  conversationTitle?: string;
  committedMessages: number;
  skippedDuplicates?: number;
  idempotent: boolean;
}

export interface ReconcileReport {
  inboxDir: string;
  scanned: number;
  ingested: string[];
  skippedAlreadyImported: string[];
  skippedUnstable: string[];
  skippedUnsupported: string[];
  failed: Array<{ filename: string; code?: string; error: string }>;
  importSessionId: string | null;
}

export interface Conversation {
  id: string;
  title: string;
  externalKey: string | null;
  sourceConfirmed: boolean;
  messageCount?: number;
  createdAt: string;
  updatedAt: string;
}

export interface AnalysisScopePreview {
  messageCount: number;
  totalMatching?: number;
  truncated?: boolean;
  estimatedChars: number;
  estimatedTokens: number;
  uniqueSenders: number;
  maskPii: boolean;
  attachmentsIncluded: boolean;
  provider: string;
  modelName: string;
  samples: Array<{
    id: string;
    senderName: string | null;
    rawTime: string | null;
    contentPreview: string;
  }>;
}

export interface AnalysisResultPayload {
  summary: string;
  highlights: Array<{ title: string; detail: string; messageIds: string[] }>;
  todos: Array<{
    task: string;
    assignee: string | null;
    dueDate: string | null;
    messageIds: string[];
  }>;
  resources: Array<{ url: string; description: string; messageIds: string[] }>;
  warnings: string[];
}

export interface AnalysisReport {
  id: string;
  title: string;
  conversationId: string | null;
  conversationTitle: string | null;
  templateType: AnalysisTemplateType;
  customPrompt: string;
  dateFrom: string | null;
  dateTo: string | null;
  maskPii: boolean;
  consentConfirmed: boolean;
  authorizedAt: string | null;
  provider: string;
  modelName: string;
  status: 'PENDING' | 'COMPLETED' | 'FAILED';
  messageCount: number;
  result: Partial<AnalysisResultPayload>;
  usage: Record<string, unknown>;
  errorMessage: string;
  createdAt: string;
  updatedAt: string;
  citedMessages?: Record<string, ParsedMessage>;
}

export interface UserSettings {
  timezoneName: string;
  retentionDays: number;
  defaultMaskPii: boolean;
  updatedAt: string;
  ai: {
    provider: string;
    modelName: string;
    cloudKeyConfigured: boolean;
  };
  receiver: {
    alias: string;
    localsendPort: number;
    inboxReady: boolean;
    publicUploadEnabled: boolean;
  };
}
