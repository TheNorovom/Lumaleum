using System;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Text;
using System.Threading.Tasks;
using Windows.Storage.Streams;
using Lumaleum.Models;
using Lumaleum.Networking;

namespace Lumaleum.Services
{
    public sealed class RenderResult
    {
        public string Title { get; set; }
        public string Url { get; set; }
        public byte[] Screenshot { get; set; }
        public string ContentType { get; set; }
        public int Width { get; set; }
        public int Height { get; set; }
        public bool HasMore { get; set; }
    }

    public sealed class HtmlSnapshotResult
    {
        public string Html { get; set; }
        public string Title { get; set; }
        public string Url { get; set; }
    }

    public sealed class TapResult
    {
        public string Action { get; set; }
        public string Url { get; set; }
        public string FieldName { get; set; }
        public string FieldType { get; set; }
        public string Value { get; set; }
        public string DownloadUrl { get; set; }
        public string FileName { get; set; }
    }

    public sealed class BrowserApiException : Exception
    {
        public BrowserApiException(HttpStatusCode statusCode, string responseBody)
            : base("HTTP " + (int)statusCode + " " + statusCode
                + (string.IsNullOrWhiteSpace(responseBody) ? string.Empty : ": " + responseBody))
        {
            StatusCode = statusCode;
            ResponseBody = responseBody ?? string.Empty;
        }

        public HttpStatusCode StatusCode { get; private set; }
        public string ResponseBody { get; private set; }
    }

    public sealed class BrowserApiClient
    {
        private readonly ServerSettings _settings;
        private readonly AppNetworkTransport _transport;

        public BrowserApiClient(ServerSettings settings)
        {
            _settings = settings;
            _transport = new AppNetworkTransport();
        }

        private string BuildUrl(string pathAndQuery)
        {
            var separator = pathAndQuery.Contains("?") ? "&" : "?";
            return _settings.BaseAddress + pathAndQuery + separator + "token="
                + Uri.EscapeDataString(_settings.Token ?? string.Empty);
        }

        private static async Task EnsureSuccessAsync(HttpResponseMessage response)
        {
            if (response.IsSuccessStatusCode)
            {
                return;
            }
            var body = response.Content == null ? string.Empty : await response.Content.ReadAsStringAsync();
            throw new BrowserApiException(response.StatusCode, body);
        }

        public async Task<RenderResult> RenderAsync(string url, int quality, bool newTab = false)
        {
            var requestUrl = BuildUrl("/api/render?url=" + Uri.EscapeDataString(url)
                + "&quality=" + quality + "&w=390&h=844"
                + (newTab ? "&new_tab=1" : ""));
            using (var response = await _transport.GetAsync(requestUrl))
            {
                await EnsureSuccessAsync(response);
                var bytes = await response.Content.ReadAsByteArrayAsync();
                var result = new RenderResult();
                result.Screenshot = bytes;
                result.ContentType = response.Content.Headers.ContentType?.MediaType ?? "image/jpeg";
                result.Width = 390;
                result.Height = 844;
                var titleHeader = response.Headers.Contains("X-Page-Title")
                    ? response.Headers.GetValues("X-Page-Title")
                    : null;
                if (titleHeader != null)
                {
                    result.Title = System.Text.Encoding.UTF8.GetString(
                        Convert.FromBase64String(string.Join("", titleHeader)));
                }
                return result;
            }
        }

        public async Task<HtmlSnapshotResult> RenderHtmlSnapshotAsync(
            string url, bool newTab = false, bool lowData = false)
        {
            var requestUrl = BuildUrl("/api/snapshot?url=" + Uri.EscapeDataString(url)
                + (newTab ? "&new_tab=1" : "") + (lowData ? "&low_data=1" : ""));
            using (var response = await _transport.GetAsync(requestUrl))
            {
                await EnsureSuccessAsync(response);
                var result = new HtmlSnapshotResult
                {
                    Html = await response.Content.ReadAsStringAsync()
                };
                if (response.Headers.Contains("X-Page-Title"))
                {
                    result.Title = Encoding.UTF8.GetString(
                        Convert.FromBase64String(string.Join("", response.Headers.GetValues("X-Page-Title"))));
                }
                if (response.Headers.Contains("X-Page-Url"))
                {
                    result.Url = string.Join("", response.Headers.GetValues("X-Page-Url"));
                }
                result.Html = LocalizeProxyUrls(result.Html);
                return result;
            }
        }

        private string LocalizeProxyUrls(string html)
        {
            if (string.IsNullOrEmpty(html)) return html;
            var baseAddress = _settings.BaseAddress;
            return html
                .Replace("=\"/api/proxy?url=", "=\"" + baseAddress + "/api/proxy?url=")
                .Replace("='/api/proxy?url=", "='" + baseAddress + "/api/proxy?url=")
                .Replace("url(\"/api/proxy?url=", "url(\"" + baseAddress + "/api/proxy?url=")
                .Replace("url(&quot;/api/proxy?url=", "url(&quot;" + baseAddress + "/api/proxy?url=")
                .Replace("url('/api/proxy?url=", "url('" + baseAddress + "/api/proxy?url=")
                .Replace("url(&#39;/api/proxy?url=", "url(&#39;" + baseAddress + "/api/proxy?url=")
                .Replace("url(/api/proxy?url=", "url(" + baseAddress + "/api/proxy?url=");
        }

        public async Task<TapResult> TapAsync(string url, int x, int y)
        {
            var requestUrl = BuildUrl("/api/tap?url=" + Uri.EscapeDataString(url)
                + "&x=" + x + "&y=" + y);
            using (var response = await _transport.GetAsync(requestUrl))
            {
                await EnsureSuccessAsync(response);
                var json = await response.Content.ReadAsStringAsync();
                return ParseTapResult(json);
            }
        }

        public async Task<TypeTextResult> TypeTextAsync(string url, string fieldName, string text)
        {
            var requestUrl = BuildUrl("/api/type?url=" + Uri.EscapeDataString(url)
                + "&field=" + Uri.EscapeDataString(fieldName));
            var content = new StringContent(text, Encoding.UTF8, "text/plain");
            using (var response = await _transport.PostAsync(requestUrl, content))
            {
                await EnsureSuccessAsync(response);
                var json = await response.Content.ReadAsStringAsync();
                return ParseTypeResult(json);
            }
        }

        public async Task<ScrollResult> ScrollAsync(string url, int deltaY)
        {
            var requestUrl = BuildUrl("/api/scroll?url=" + Uri.EscapeDataString(url)
                + "&dy=" + deltaY);
            using (var response = await _transport.GetAsync(requestUrl))
            {
                await EnsureSuccessAsync(response);
                var bytes = await response.Content.ReadAsByteArrayAsync();
                return new ScrollResult { Screenshot = bytes };
            }
        }

        public async Task<PollResult> PollFrameAsync(string url, string lastEtag)
        {
            var requestUrl = BuildUrl("/api/poll?url=" + Uri.EscapeDataString(url));
            using (var response = await _transport.GetAsync(requestUrl, lastEtag))
            {
                if (response.StatusCode == HttpStatusCode.NotModified
                    || response.StatusCode == HttpStatusCode.NoContent)
                {
                    return new PollResult { NotModified = true, ETag = lastEtag };
                }
                await EnsureSuccessAsync(response);
                var result = new PollResult
                {
                    Screenshot = await response.Content.ReadAsByteArrayAsync(),
                    ETag = lastEtag
                };
                if (response.Headers.Contains("ETag"))
                {
                    result.ETag = string.Join("", response.Headers.GetValues("ETag"));
                }
                if (response.Headers.Contains("X-Page-Url"))
                {
                    result.Url = string.Join("", response.Headers.GetValues("X-Page-Url"));
                }
                return result;
            }
        }

        public async Task<NavigationResult> GoBackAsync(string url)
        {
            return await GetNavigationResult("/api/back?url=" + Uri.EscapeDataString(url));
        }

        public async Task<NavigationResult> GoForwardAsync(string url)
        {
            return await GetNavigationResult("/api/forward?url=" + Uri.EscapeDataString(url));
        }

        private async Task<NavigationResult> GetNavigationResult(string pathAndQuery)
        {
            using (var response = await _transport.GetAsync(BuildUrl(pathAndQuery)))
            {
                await EnsureSuccessAsync(response);
                var json = await response.Content.ReadAsStringAsync();
                var obj = Windows.Data.Json.JsonObject.Parse(json);
                return new NavigationResult
                {
                    Url = obj.ContainsKey("url") ? obj.GetNamedValue("url").GetString() : string.Empty
                };
            }
        }

        public async Task<NavigationResult> SubmitFormAsync(
            string url, string action, string method, string fieldsJson)
        {
            var payload = new Windows.Data.Json.JsonObject();
            payload.SetNamedValue("url", Windows.Data.Json.JsonValue.CreateStringValue(url));
            payload.SetNamedValue("action", Windows.Data.Json.JsonValue.CreateStringValue(action ?? string.Empty));
            payload.SetNamedValue("method", Windows.Data.Json.JsonValue.CreateStringValue(method ?? "GET"));
            payload.SetNamedValue(
                "fields",
                Windows.Data.Json.JsonValue.Parse(string.IsNullOrWhiteSpace(fieldsJson) ? "[]" : fieldsJson));
            return await PostNavigationAsync("/api/form", payload);
        }

        public async Task<NavigationResult> ClickElementAsync(
            string url, string selector, string text, string idx = "")
        {
            var payload = new Windows.Data.Json.JsonObject();
            payload.SetNamedValue("url", Windows.Data.Json.JsonValue.CreateStringValue(url));
            payload.SetNamedValue("selector", Windows.Data.Json.JsonValue.CreateStringValue(selector ?? string.Empty));
            payload.SetNamedValue("text", Windows.Data.Json.JsonValue.CreateStringValue(text ?? string.Empty));
            payload.SetNamedValue("idx", Windows.Data.Json.JsonValue.CreateStringValue(idx ?? string.Empty));
            return await PostNavigationAsync("/api/click", payload);
        }

        private async Task<NavigationResult> PostNavigationAsync(
            string path, Windows.Data.Json.JsonObject payload)
        {
            var content = new StringContent(payload.Stringify(), Encoding.UTF8, "application/json");
            using (var response = await _transport.PostAsync(BuildUrl(path), content))
            {
                await EnsureSuccessAsync(response);
                var obj = Windows.Data.Json.JsonObject.Parse(
                    await response.Content.ReadAsStringAsync());
                return new NavigationResult
                {
                    Action = obj.ContainsKey("action") ? obj.GetNamedValue("action").GetString() : string.Empty,
                    Url = obj.ContainsKey("url") ? obj.GetNamedValue("url").GetString() : string.Empty,
                    Html = obj.ContainsKey("html") ? obj.GetNamedValue("html").GetString() : string.Empty,
                    Title = obj.ContainsKey("title") ? obj.GetNamedValue("title").GetString() : string.Empty
                };
            }
        }

        public async Task<string> DownloadFileAsync(string fileUrl)
        {
            var requestUrl = BuildUrl("/api/proxy?url=" + Uri.EscapeDataString(fileUrl));
            using (var response = await _transport.GetAsync(requestUrl))
            {
                await EnsureSuccessAsync(response);
                var bytes = await response.Content.ReadAsByteArrayAsync();
                var fileName = response.Content.Headers.ContentDisposition?.FileName?.Trim('"')
                    ?? "download.bin";
                var folder = Windows.Storage.ApplicationData.Current.LocalFolder;
                var file = await folder.CreateFileAsync(fileName, Windows.Storage.CreationCollisionOption.GenerateUniqueName);
                using (var stream = await file.OpenStreamForWriteAsync())
                {
                    await stream.WriteAsync(bytes, 0, bytes.Length);
                }
                return file.Path;
            }
        }

        public async Task<bool> CheckConnectionAsync()
        {
            try
            {
                var requestUrl = _settings.BaseAddress + "/api/health";
                using (var response = await _transport.GetAsync(requestUrl))
                {
                    return response.IsSuccessStatusCode;
                }
            }
            catch
            {
                return false;
            }
        }

        public async Task<string> GetStatusAsync()
        {
            var requestUrl = BuildUrl("/api/status");
            using (var response = await _transport.GetAsync(requestUrl))
            {
                await EnsureSuccessAsync(response);
                return await response.Content.ReadAsStringAsync();
            }
        }

        private static TapResult ParseTapResult(string json)
        {
            var result = new TapResult();
            try
            {
                var obj = Windows.Data.Json.JsonObject.Parse(json);
                if (obj.ContainsKey("action")) result.Action = obj.GetNamedValue("action").GetString();
                if (obj.ContainsKey("url")) result.Url = obj.GetNamedValue("url").GetString();
                if (obj.ContainsKey("field")) result.FieldName = obj.GetNamedValue("field").GetString();
                if (obj.ContainsKey("type")) result.FieldType = obj.GetNamedValue("type").GetString();
                if (obj.ContainsKey("value")) result.Value = obj.GetNamedValue("value").GetString();
                if (obj.ContainsKey("download_url")) result.DownloadUrl = obj.GetNamedValue("download_url").GetString();
                if (obj.ContainsKey("file_name")) result.FileName = obj.GetNamedValue("file_name").GetString();
            }
            catch
            {
                result.Action = "none";
            }
            return result;
        }

        private static TypeTextResult ParseTypeResult(string json)
        {
            var result = new TypeTextResult();
            try
            {
                var obj = Windows.Data.Json.JsonObject.Parse(json);
                if (obj.ContainsKey("action")) result.Action = obj.GetNamedValue("action").GetString();
                if (obj.ContainsKey("url")) result.Url = obj.GetNamedValue("url").GetString();
            }
            catch
            {
                result.Action = "none";
            }
            return result;
        }
    }

    public sealed class PollResult
    {
        public bool NotModified { get; set; }
        public byte[] Screenshot { get; set; }
        public string ETag { get; set; }
        public string Url { get; set; }
    }

    public sealed class NavigationResult
    {
        public string Action { get; set; }
        public string Url { get; set; }
        public string Html { get; set; }
        public string Title { get; set; }
    }

    public sealed class ScrollResult
    {
        public byte[] Screenshot { get; set; }
    }

    public sealed class TypeTextResult
    {
        public string Action { get; set; }
        public string Url { get; set; }
    }
}
