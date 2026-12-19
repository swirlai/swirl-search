'''
@author:     Sid Probstein
@contact:    sid@swirl.today
'''

from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse

def getSearchProviderQueryProcessorsDefault():
    return ["AdaptiveQueryProcessor"]

def getSearchProviderResultProcessorsDefault():
    return ["MappingResultProcessor","DateFinderResultProcessor","CosineRelevancyResultProcessor"]

MAX_QUERY_STRING_LENGTH = 2048
class FlexibleChoiceField(models.CharField):
    """
    Allow choices and free text so we can have a user named and shared query transform
    in a search provider
    """
    def __init__(self, *args, **kwargs):
        self.custom_choices = kwargs.pop("choices", [])
        super().__init__(*args, **kwargs)

    def deconstruct(self):
        name, path, args, kwargs = super().deconstruct()
        kwargs["choices"] = self.custom_choices
        return name, path, args, kwargs

    def to_python(self, value):
        if value in dict(self.custom_choices):
            return value
        return super().to_python(value)

    def validate(self, value, model_instance):
        if value not in dict(self.custom_choices):
            return super().validate(value, model_instance)

class Authenticator(models.Model):
    name = models.CharField(max_length=100)

class OauthToken(models.Model):
    owner = models.ForeignKey('auth.User', on_delete=models.CASCADE)
    idp = models.CharField(max_length=32, default='Microsoft')
    token = models.CharField(max_length=4096)
    refresh_token = models.CharField(max_length=4096, blank=True, null=True)
    class Meta:
        unique_together = [['owner', 'idp']]

class SearchProvider(models.Model):
    id = models.BigAutoField(primary_key=True)
    name = models.CharField(max_length=200)
    owner = models.ForeignKey('auth.User', on_delete=models.CASCADE)
    shared = models.BooleanField(default=False)
    date_created = models.DateTimeField(auto_now_add=True)
    date_updated = models.DateTimeField(auto_now=True)
    active = models.BooleanField(default=True)
    default = models.BooleanField(default=True)
    AUTHENTICATOR_CHOICES = [
        ('Microsoft', 'Microsoft Authentication')
    ]
    authenticator = models.CharField(max_length=200, default='', blank=True, choices=AUTHENTICATOR_CHOICES)
    CONNECTORS_AUTHENTICATORS = dict({
        'M365OutlookMessages': 'Microsoft',
        'M365OneDrive': 'Microsoft',
        'M365OutlookCalendar': 'Microsoft',
        'M365SharePointSites': 'Microsoft',
        'MicrosoftTeams': 'Microsoft',
    })
    CONNECTOR_CHOICES = [
        ('ChatGPT', 'ChatGPT Query String'),
        ('GenAI', 'Generative AI'),
        ('RequestsGet', 'HTTP/GET returning JSON'),
        ('RequestsPost', 'HTTP/POST returning JSON'),
        ('ContextDev', 'Context Web Search'),
        ('Elastic', 'Elasticsearch Query String'),
        ('OpenSearch', 'OpenSearch Query String'),
        ('QdrantDB', 'QdrantDB'),
        # Uncomment the line below to enable PostgreSQL
        # ('PostgreSQL', 'PostgreSQL'),
        ('BigQuery', 'Google BigQuery'),
        ('Sqlite3', 'Sqlite3'),
        ('M365OutlookMessages', 'M365 Outlook Messages'),
        ('M365OneDrive', 'M365 One Drive'),
        ('M365OutlookCalendar', 'M365 Outlook Calendar'),
        ('M365SharePointSites', 'M365 SharePoint Sites'),
        ('MicrosoftTeams', 'Microsoft Teams'),
        ('MongoDB', 'MongoDB'),
        ('Oracle','Oracle'),
        ('Snowflake','Snowflake'),
        ('PineconeDB','PineconeDB'),
        ('TantivyIndex', 'SWIRL Tantivy Index'),
    ]
    connector = models.CharField(max_length=200, default='RequestsGet', choices=CONNECTOR_CHOICES)
    url = models.CharField(max_length=2048, default=str, blank=True)
    query_template = models.CharField(max_length=2048, default='{url}?q={query_string}', blank=True)
    query_template_json = models.JSONField(default={}, blank=True)
    post_query_template = models.JSONField(default={}, blank=True)
    QUERY_PROCESSOR_CHOICES = [
        ('GenericQueryProcessor', 'GenericQueryProcessor'),
        ('TestQueryProcessor', 'TestQueryProcessor'),
        ('GenAIQueryProcessor', 'GenAIQueryProcessor'),
        ('AdaptiveQueryProcessor', 'AdaptiveQueryProcessor'),
        ('NoModQueryProcessor', 'NoModQueryProcessor'),
        ('SpellcheckQueryProcessor', 'SpellcheckQueryProcessor'),
        ('RemovePIIQueryProcessor', 'RemovePIIQueryProcessor'),
    ]
    query_processors = models.JSONField(default=getSearchProviderQueryProcessorsDefault, blank=True)
    query_mappings = models.CharField(max_length=2048, default=str, blank=True)
    RESULT_PROCESSOR_CHOICES = [
        ('GenericResultProcessor', 'GenericResultProcessor'),
        ('DuplicateHalfResultProcessor', 'DuplicateHalfResultProcessor'),
        ('TestResultProcessor', 'TestResultProcessor'),
        ('MappingResultProcessor', 'MappingResultProcessor'),
        ('DateFinderResultProcessor','DateFinderResultProcessor'),
        ('DedupeByFieldResultProcessor', 'DedupeByFieldResultProcessor'),
        ('LenLimitingResultProcessor', 'LenLimitingResultProcessor'),
        ('CleanTextResultProcessor','CleanTextResultProcessor'),
        ('RequireQueryStringInTitleResultProcessor','RequireQueryStringInTitleResultProcessor'),
        ('AutomaticPayloadMapperResultProcessor', 'AutomaticPayloadMapperResultProcessor'),
        ('CosineRelevancyResultProcessor','CosineRelevancyResultProcessor'),
        ('RedactPIIResultProcessor', 'RedactPIIResultProcessor'),
    ]
    response_mappings = models.CharField(max_length=2048, default=str, blank=True)

    ## if set, and the field exists in the results set, records w/ the same value will
    ## be grouped together and only one result will be returned to the caller

    result_grouping_field = models.CharField(max_length=1024, default=str, blank=True)
    result_processors = models.JSONField(default=getSearchProviderResultProcessorsDefault, blank=True)
    result_mappings = models.CharField(max_length=2048, default=str, blank=True)
    results_per_query = models.IntegerField(default=10)
    eval_credentials = models.CharField(max_length=100, default=str, blank=True)
    credentials = models.CharField(max_length=512, default=str, blank=True)
    tags = models.JSONField(default=list)
    http_request_headers = models.JSONField(default={}, blank=True)
    page_fetch_config_json = models.JSONField(default={}, blank=True)
    # Free-form provider configuration, keyed by namespace. SWIRL's own keys
    # live under config['swirl']; today that is
    # config['swirl']['scope_unrestricted'] (see swirl/scope.py).
    config = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ['id']
        verbose_name = "SearchProvider"
        verbose_name_plural = "SearchProviders"

    def clean(self):
        # Sources that return the whole tenant when queried without a scope
        # cannot be activated until the scope is set. See swirl/scope.py.
        super().clean()
        from swirl.scope import check_scope
        error = check_scope(self)
        if error:
            raise ValidationError({'query_template': error})

    def get_absolute_url(self):
        # Returns the URL to access
        return reverse('model-detail-view', args=[str(self.id)])

    def __str__(self):
        return self.name

def getSearchPreQueryProcessorsDefault():
    return []

def getSearchPostResultProcessorsDefault():
    return ["DedupeByFieldPostResultProcessor","CosineRelevancyPostResultProcessor"]

class Search(models.Model):
    id = models.BigAutoField(primary_key=True)
    owner = models.ForeignKey('auth.User', on_delete=models.CASCADE)
    date_created = models.DateTimeField(auto_now_add=True)
    date_updated = models.DateTimeField(auto_now=True)
    query_string = models.CharField(max_length=MAX_QUERY_STRING_LENGTH, default=str)
    query_string_processed = models.CharField(max_length=MAX_QUERY_STRING_LENGTH, default=str, blank=True)
    SORT_CHOICES = [
        ('relevancy', 'relevancy'),
        ('date', 'date')
    ]
    sort = models.CharField(max_length=50, default='relevancy', blank=True)
    results_requested = models.IntegerField(default=10)
    searchprovider_list = models.JSONField(default=list, blank=True)
    subscribe = models.BooleanField(default=False)
    status = models.CharField(max_length=50, default='NEW_SEARCH')
    time = models.FloatField(default=0.0)
    PRE_QUERY_PROCESSOR_CHOICES = [
        ('ChatGPTQueryProcessor', 'ChatGPTQueryProcessor'),
        ('GenAIQueryProcessor', 'GenAIQueryProcessor'),
        ('GenericQueryProcessor', 'GenericQueryProcessor'),
        ('TestQueryProcessor', 'TestQueryProcessor'),
        ('SpellcheckQueryProcessor', 'SpellcheckQueryProcessor')
    ]
    pre_query_processors = models.JSONField(default=getSearchPreQueryProcessorsDefault, blank=True)
    POST_RESULT_PROCESSOR_CHOICES = [
        ('CosineRelevancyPostResultProcessor', 'CosineRelevancyPostResultProcessor'),
        ('DropIrrelevantPostResultProcessor','DropIrrelevantPostResultProcessor'),
        ('DedupeByFieldPostResultProcessor', 'DedupeByFieldPostResultProcessor'),
        ('DedupeBySimilarityPostResultProcessor', 'DedupeBySimilarityPostResultProcessor'),
        ('RedactPIIPostResultProcessor', 'RedactPIIPostResultProcessor'),
    ]
    post_result_processors = models.JSONField(default=getSearchPostResultProcessorsDefault, blank=True)
    result_url = models.CharField(max_length=2048, default='/swirl/results?search_id=%d&result_mixer=%s', blank=True)
    new_result_url = models.CharField(max_length=2048, default='/swirl/results?search_id=%d&result_mixer=RelevancyNewItemsMixer', blank=True)
    messages = models.JSONField(default=list, blank=True)
    MIXER_CHOICES = [
        ('DateMixer', 'DateMixer'),
        ('DateNewItemsMixer', 'DateNewItemsMixer'),
        ('RelevancyMixer', 'RelevancyMixer'),
        ('RelevancyNewItemsMixer', 'RelevancyNewItemsMixer'),
        ('RoundRobinMixer', 'RoundRobinMixer'),
        ('Stack1Mixer', 'Stack1Mixer'),
        ('Stack2Mixer', 'Stack2Mixer'),
        ('Stack3Mixer', 'Stack3Mixer'),
        ('StackNMixer', 'StackNMixer')
    ]
    result_mixer = models.CharField(max_length=200, default='RelevancyMixer', choices=MIXER_CHOICES)
    # Per-search payload connectors can read. The search view stores the
    # Backstage query params under the 'backstage' key
    # (TECH_DESIGN_swirl_for_backstage.md section 3.5); every other connector
    # ignores it.
    query_template_json = models.JSONField(default=dict, blank=True)
    RETENTION_CHOICES = [
        (0, 'Never expire'),
        (1, 'Expire after 1 hour'),
        (2, 'Expire after 1 day'),
        (3, 'Expire after 1 month')
    ]
    retention = models.IntegerField(default=0, choices=RETENTION_CHOICES)
    tags = models.JSONField(default=list)

    class Meta:
        ordering = ['-date_updated']

    def get_absolute_url(self):
        # Returns the URL to access
        return reverse('model-detail-view', args=[str(self.id)])

    def __str__(self):
        signature = str(self.id) + ':' + str(self.searchprovider_list) + ':' + self.query_string
        return signature

class Result(models.Model):
    id = models.BigAutoField(primary_key=True)
    owner = models.ForeignKey('auth.User', on_delete=models.CASCADE)
    date_created = models.DateTimeField(auto_now_add=True)
    date_updated = models.DateTimeField(auto_now=True)
    search_id = models.ForeignKey(Search, on_delete=models.CASCADE)
    provider_id = models.IntegerField(default=0)
    searchprovider = models.CharField(max_length=50, default=str)
    query_string_to_provider = models.CharField(max_length=MAX_QUERY_STRING_LENGTH, default=str)
    result_processor_json_feedback = models.JSONField(default=list)
    query_to_provider = models.CharField(max_length=MAX_QUERY_STRING_LENGTH, default=str)
    query_processors = models.JSONField(default=list, blank=True)
    result_processors = models.JSONField(default=list, blank=True)
    messages = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=20, default=str)
    retrieved = models.IntegerField(default=0)
    found = models.IntegerField(default=0)
    time = models.FloatField(default=0.0)
    json_results = models.JSONField(default=list)
    tags = models.JSONField(default=list)

    class Meta:
        ordering = ['-date_updated']

    def get_absolute_url(self):
        # Returns the URL to access
        return reverse('model-detail-view', args=[str(self.id)])

    def __str__(self):
        signature = str(self.id) + ':' + str(self.search_id) + ':' + str(self.searchprovider)
        return signature

class QueryTransform(models.Model) :
    id = models.BigAutoField(primary_key=True)
    name = models.CharField(max_length=255)
    owner = models.ForeignKey('auth.User', on_delete=models.CASCADE)
    shared = models.BooleanField(default=False)
    date_created = models.DateTimeField(auto_now_add=True)
    date_updated = models.DateTimeField(auto_now=True)
    QUERY_TRASNSFORM_TYPE_CHOICES = [
        ('rewrite', 'Rewrite'),
        ('synonym', 'Synonym' ),
        ('bag', 'Synonym Bag' )
    ]
    qrx_type =  models.CharField(max_length=64, default='rewrite', choices=QUERY_TRASNSFORM_TYPE_CHOICES)
    config_content = models.TextField()
    class Meta:
        unique_together = [
            ('name', 'qrx_type'),
        ]
        verbose_name = "QueryTransform"
        verbose_name_plural = "QueryTransforms"


class AIProvider(models.Model):
    id = models.BigAutoField(primary_key=True)
    name = models.CharField(max_length=255)
    owner = models.ForeignKey('auth.User', on_delete=models.CASCADE)
    shared = models.BooleanField(default=True)
    date_created = models.DateTimeField(auto_now_add=True)
    date_updated = models.DateTimeField(auto_now=True)
    active = models.BooleanField(default=True)
    api_key = models.CharField(max_length=512, default=str, blank=True)
    model = models.CharField(max_length=255, default=str, blank=True)
    config = models.JSONField(default=dict, blank=True)
    tags = models.JSONField(default=list, blank=False)
    defaults = models.JSONField(default=list, blank=False)
    prompt_overrides = models.JSONField(default=dict, blank=True)

    def get_absolute_url(self):
        return reverse('model-detail-view', args=[str(self.id)])

    def __str__(self):
        return self.name

    def get_family(self):
        """Return the AI provider family for fallback restriction.

        Returns config['family'] if set (lowercased), else the provider's
        own name (lowercased) so providers without an explicit family
        don't share a fallback pool with anyone else.
        """
        cfg = self.config or {}
        fam = cfg.get('family')
        if fam:
            return str(fam).lower()
        return (self.name or '').lower()

    class Meta:
        ordering = ['-date_updated']
        verbose_name = "AIProvider"
        verbose_name_plural = "AIProviders"


class SearchIndexGeneration(models.Model):
    '''
    Bookkeeping for the Tantivy index generations created by the Backstage
    ingest API (TECH_DESIGN_swirl_for_backstage.md section 3.2).

    The filesystem under SWIRL_TANTIVY_DATA_DIR is the source of truth. These
    rows exist so the admin and GET /swirl/index/ can show what happened
    without walking every generation directory.
    '''
    STATE_OPEN = 'open'
    STATE_LIVE = 'live'
    STATE_ABORTED = 'aborted'
    STATE_RETIRED = 'retired'
    STATE_CHOICES = [
        (STATE_OPEN, 'Open'),
        (STATE_LIVE, 'Live'),
        (STATE_ABORTED, 'Aborted'),
        (STATE_RETIRED, 'Retired'),
    ]

    id = models.BigAutoField(primary_key=True)
    type = models.CharField(max_length=64)
    generation = models.CharField(max_length=32)
    state = models.CharField(max_length=16, default=STATE_OPEN, choices=STATE_CHOICES)
    doc_count = models.IntegerField(default=0)
    bytes = models.BigIntegerField(default=0)
    started_at = models.DateTimeField(auto_now_add=True)
    finalized_at = models.DateTimeField(blank=True, null=True)
    started_by = models.ForeignKey('auth.User', on_delete=models.SET_NULL,
                                   blank=True, null=True)

    class Meta:
        ordering = ['-started_at']
        unique_together = [['type', 'generation']]
        verbose_name = "SearchIndexGeneration"
        verbose_name_plural = "SearchIndexGenerations"

    def __str__(self):
        return '{}/{} ({})'.format(self.type, self.generation, self.state)
