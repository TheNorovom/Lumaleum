using Windows.Storage;

namespace Lumaleum.Models
{
    public sealed class ServerSettings
    {
        private const string HostKey = "ServerHost";
        private const string PortKey = "ServerPort";
        private const string TokenKey = "ServerToken";
        private const string QualityKey = "CompressionQuality";
        private const string LowDataKey = "LowDataMode";
        private const string HtmlModeKey = "UseHtmlSnapshotMode";

        public ServerSettings()
        {
            Host = "192.168.0.107";
            Port = 8081;
            Token = string.Empty;
            Quality = 70;
            LowDataMode = false;
            UseHtmlSnapshotMode = true;
        }

        public string Host { get; set; }
        public int Port { get; set; }
        public string Token { get; set; }
        public int Quality { get; set; }
        public bool LowDataMode { get; set; }
        public bool UseHtmlSnapshotMode { get; set; }

        public string BaseAddress
        {
            get { return "http://" + Host + ":" + Port; }
        }

        public static ServerSettings Load()
        {
            var settings = new ServerSettings();
            var values = ApplicationData.Current.LocalSettings.Values;
            if (values.ContainsKey(HostKey))
            {
                settings.Host = (string)values[HostKey];
            }
            if (values.ContainsKey(PortKey))
            {
                int port;
                if (int.TryParse((string)values[PortKey], out port))
                {
                    settings.Port = port;
                }
            }
            if (values.ContainsKey(TokenKey))
            {
                settings.Token = (string)values[TokenKey];
            }
            if (values.ContainsKey(QualityKey))
            {
                int quality;
                if (int.TryParse((string)values[QualityKey], out quality))
                {
                    settings.Quality = quality;
                }
            }
            if (values.ContainsKey(LowDataKey))
            {
                settings.LowDataMode = (bool)values[LowDataKey];
            }
            if (values.ContainsKey(HtmlModeKey))
            {
                settings.UseHtmlSnapshotMode = (bool)values[HtmlModeKey];
            }
            return settings;
        }

        public void Save()
        {
            var values = ApplicationData.Current.LocalSettings.Values;
            values[HostKey] = Host ?? string.Empty;
            values[PortKey] = Port.ToString();
            values[TokenKey] = Token ?? string.Empty;
            values[QualityKey] = Quality.ToString();
            values[LowDataKey] = LowDataMode;
            values[HtmlModeKey] = UseHtmlSnapshotMode;
        }
    }
}
