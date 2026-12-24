using System;
using System.IO;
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

    public sealed class TapResult
    {
        public string Action { get; set; }
        public string Url { get; set; }
        public string FieldName { get; set; }
        public string FieldType { get; set; }
        public string DownloadUrl { get; set; }
        public string FileName { get; set; }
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

        private string TokenQuery
        {
            get { return "?token=" + Uri.EscapeDataString(_settings.Token ?? string.Empty); }
        }

        public async Task<RenderResult> RenderAsync(string url, int quality)
        {
            var requestUrl = _settings.BaseAddress + "/api/render?url=" + Uri.EscapeDataString(url)
                + "&quality=" + quality + "&w=480&h=800" + TokenQuery;
            using (var response = await _transport.GetAsync(requestUrl))
            {
                response.EnsureSuccessStatusCode();
                var bytes = await response.Content.ReadAsByteArrayAsync();
                var result = new RenderResult();
                result.Screenshot = bytes;
                result.ContentType = response.Content.Headers.ContentType?.MediaType ?? "image/jpeg";
                result.Width = 480;
                result.Height = 800;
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

        public async Task<TapResult> TapAsync(string url, int x, int y)
        {
            var requestUrl = _settings.BaseAddress + "/api/tap?url=" + Uri.EscapeDataString(url)
                + "&x=" + x + "&y=" + y + TokenQuery;
            using (var response = await _transport.GetAsync(requestUrl))
            {
                response.EnsureSuccessStatusCode();
                var json = await response.Content.ReadAsStringAsync();
                return ParseTapResult(json);
            }
        }

        public async Task<TypeTextResult> TypeTextAsync(string url, string fieldName, string text)
        {
            var requestUrl = _settings.BaseAddress + "/api/type?url=" + Uri.EscapeDataString(url)
                + "&field=" + Uri.EscapeDataString(fieldName) + TokenQuery;
            var content = new StringContent(text, Encoding.UTF8, "text/plain");
            using (var response = await _transport.PostAsync(requestUrl, content))
            {
                response.EnsureSuccessStatusCode();
                var json = await response.Content.ReadAsStringAsync();
                return ParseTypeResult(json);
            }
        }

        public async Task<ScrollResult> ScrollAsync(string url, int deltaY)
        {
            var requestUrl = _settings.BaseAddress + "/api/scroll?url=" + Uri.EscapeDataString(url)
                + "&dy=" + deltaY + TokenQuery;
            using (var response = await _transport.GetAsync(requestUrl))
            {
                response.EnsureSuccessStatusCode();
                var bytes = await response.Content.ReadAsByteArrayAsync();
                return new ScrollResult { Screenshot = bytes };
            }
        }

        public async Task<string> DownloadFileAsync(string fileUrl)
        {
            var requestUrl = _settings.BaseAddress + "/api/proxy?url=" + Uri.EscapeDataString(fileUrl) + TokenQuery;
            using (var response = await _transport.GetAsync(requestUrl))
            {
                response.EnsureSuccessStatusCode();
                var bytes = await response.Content.ReadAsByteArrayAsync();
                var fileName = response.Content.Headers.ContentDisposition?.FileName?.Trim('"')
                    ?? "download.bin";
                var folder = Windows.Storage.KnownFolders.RemovableDevice;
                try
                {
                    folder = Windows.Storage.KnownFolders.Downloads;
                }
                catch
                {
                }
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
            var requestUrl = _settings.BaseAddress + "/api/status" + TokenQuery;
            using (var response = await _transport.GetAsync(requestUrl))
            {
                response.EnsureSuccessStatusCode();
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
