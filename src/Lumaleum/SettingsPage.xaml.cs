using System;
using Windows.UI.Xaml;
using Windows.UI.Xaml.Controls;
using Lumaleum.Models;
using Lumaleum.Services;

namespace Lumaleum
{
    public sealed partial class SettingsPage : Page
    {
        private BrowserApiClient _api;

        public SettingsPage()
        {
            this.InitializeComponent();
        }

        private void OnPageLoaded(object sender, RoutedEventArgs e)
        {
            var settings = ServerSettings.Load();
            HostBox.Text = settings.Host;
            PortBox.Text = settings.Port.ToString();
            TokenBox.Password = settings.Token;
            QualitySlider.Value = settings.Quality;
            LowDataToggle.IsOn = settings.LowDataMode;
            HtmlModeToggle.IsOn = settings.UseHtmlSnapshotMode;
            _api = new BrowserApiClient(settings);
        }

        private void OnBackClick(object sender, RoutedEventArgs e)
        {
            Frame.GoBack();
        }

        private void OnSaveClick(object sender, RoutedEventArgs e)
        {
            var settings = new ServerSettings
            {
                Host = HostBox.Text.Trim(),
                Port = int.Parse(PortBox.Text.Trim()),
                Token = TokenBox.Password,
                Quality = (int)QualitySlider.Value,
                LowDataMode = LowDataToggle.IsOn,
                UseHtmlSnapshotMode = HtmlModeToggle.IsOn,
            };
            settings.Save();
            StatusText.Text = "Настройки сохранены.";
        }

        private async void OnCheckClick(object sender, RoutedEventArgs e)
        {
            StatusText.Text = "Проверка соединения…";
            var settings = new ServerSettings
            {
                Host = HostBox.Text.Trim(),
                Port = int.Parse(PortBox.Text.Trim()),
                Token = TokenBox.Password,
            };
            var api = new BrowserApiClient(settings);
            var ok = await api.CheckConnectionAsync();
            StatusText.Text = ok ? "Соединение установлено." : "Не удалось подключиться.";
        }

        private void OnHistoryClick(object sender, RoutedEventArgs e)
        {
            Frame.Navigate(typeof(HistoryPage));
        }

        private void OnBookmarksClick(object sender, RoutedEventArgs e)
        {
            Frame.Navigate(typeof(BookmarksPage));
        }

        private void OnClearHistoryClick(object sender, RoutedEventArgs e)
        {
            HistoryStore.Current.Clear();
            HistoryStore.Current.Save();
            StatusText.Text = "История очищена.";
        }
    }
}
