using System;
using System.Net.Http;
using System.Threading.Tasks;

namespace Lumaleum.Networking
{
    public sealed class AppNetworkTransport
    {
        private static readonly HttpClient Client = new HttpClient();

        static AppNetworkTransport()
        {
            Client.Timeout = TimeSpan.FromSeconds(120);
            Client.DefaultRequestHeaders.UserAgent.ParseAdd("Lumaleum/1.0 (Windows 10 Mobile; Lumia 640 XL)");
        }

        public Task<HttpResponseMessage> GetAsync(string url)
        {
            return Client.GetAsync(url);
        }

        public async Task<HttpResponseMessage> GetAsync(string url, string ifNoneMatch)
        {
            using (var request = new HttpRequestMessage(HttpMethod.Get, url))
            {
                if (!string.IsNullOrEmpty(ifNoneMatch))
                {
                    request.Headers.TryAddWithoutValidation("If-None-Match", ifNoneMatch);
                }
                return await Client.SendAsync(request);
            }
        }

        public Task<HttpResponseMessage> PostAsync(string url, HttpContent content)
        {
            return Client.PostAsync(url, content);
        }

        public Task<HttpResponseMessage> DeleteAsync(string url)
        {
            return Client.DeleteAsync(url);
        }
    }
}
