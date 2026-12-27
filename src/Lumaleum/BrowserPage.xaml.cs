using System;
using System.Threading.Tasks;
using Windows.Storage.Streams;
using Windows.UI.Xaml;
using Windows.UI.Xaml.Controls;
using Windows.UI.Xaml.Media.Imaging;
using Windows.UI.Xaml.Navigation;
using Lumaleum.Models;
using Lumaleum.Services;

namespace Lumaleum
{
    public sealed partial class BrowserPage : Page
    {
        private BrowserApiClient _api;
        private TabItem _currentTab;
        private string _currentField;
        private bool _isNavigating;

        public BrowserPage()
        {
            this.InitializeComponent();
            LoadSettings();
        }

        private void LoadSettings()
        {
            _api = new BrowserApiClient(ServerSettings.Load());
        }

        protected override async void OnNavigatedTo(NavigationEventArgs e)
        {
            LoadSettings();
            _currentTab = TabManager.Current.GetActiveTab();
            if (_currentTab != null && !string.IsNullOrEmpty(_currentTab.Url))
            {
                await RenderAsync(_currentTab.Url);
            }
            else
            {
                LoadingText.Text = "Введите адрес в строке выше";
                LoadingText.Visibility = Visibility.Visible;
            }
        }

        public async Task NavigateAsync(string input)
        {
            StatusText.Text = string.Empty;
            StatusText.Visibility = Visibility.Collapsed;
            if (string.IsNullOrWhiteSpace(input))
            {
                return;
            }
            var url = NormalizeUrl(input);
            if (_currentTab != null)
            {
                _currentTab.Url = url;
                _currentTab.Title = url;
                _currentTab.LastVisited = DateTime.Now;
            }
            HistoryStore.Current.Add(url, url);
            await RenderAsync(url);
        }

        public async Task RefreshAsync()
        {
            StatusText.Text = string.Empty;
            StatusText.Visibility = Visibility.Collapsed;
            if (_currentTab != null && !string.IsNullOrEmpty(_currentTab.Url))
            {
                await RenderAsync(_currentTab.Url);
            }
        }

        public async Task GoBackAsync()
        {
            await Task.CompletedTask;
        }

        public async Task GoForwardAsync()
        {
            await Task.CompletedTask;
        }

        private string NormalizeUrl(string input)
        {
            if (input.StartsWith("http://") || input.StartsWith("https://"))
            {
                return input;
            }
            if (input.Contains(".") && !input.Contains(" "))
            {
                return "https://" + input;
            }
            return "https://www.startpage.com/sp/search?query=" + Uri.EscapeDataString(input);
        }

        private static string DescribeError(Exception ex)
        {
            var apiException = ex as BrowserApiException;
            if (apiException != null)
            {
                return "HTTP " + (int)apiException.StatusCode + " " + apiException.StatusCode
                    + (string.IsNullOrWhiteSpace(apiException.ResponseBody)
                        ? string.Empty
                        : ": " + apiException.ResponseBody);
            }
            return ex.Message;
        }

        private async Task SetScreenshotAsync(byte[] screenshot)
        {
            using (var stream = new InMemoryRandomAccessStream())
            {
                using (var writer = new DataWriter(stream))
                {
                    writer.WriteBytes(screenshot);
                    await writer.StoreAsync();
                    writer.DetachStream();
                }
                stream.Seek(0);
                var bitmap = new BitmapImage();
                await bitmap.SetSourceAsync(stream);
                PageImage.Source = bitmap;
            }
            PageImage.Visibility = Visibility.Visible;
            LoadingText.Visibility = Visibility.Collapsed;
        }

        private async Task RenderAsync(string url)
        {
            StatusText.Text = string.Empty;
            StatusText.Visibility = Visibility.Collapsed;
            if (_isNavigating)
            {
                return;
            }
            _isNavigating = true;
            LoadSettings();
            var settings = ServerSettings.Load();
            LoadingText.Text = "Загрузка…";
            LoadingText.Visibility = Visibility.Visible;
            PageImage.Visibility = Visibility.Collapsed;
            try
            {
                var quality = settings.LowDataMode ? 40 : settings.Quality;
                var result = await _api.RenderAsync(url, quality);
                if (result.Screenshot != null && result.Screenshot.Length > 0)
                {
                    await SetScreenshotAsync(result.Screenshot);
                    if (_currentTab != null && !string.IsNullOrEmpty(result.Title))
                    {
                        _currentTab.Title = result.Title;
                    }
                }
                else
                {
                    LoadingText.Text = "Пустой ответ сервера";
                    LoadingText.Visibility = Visibility.Visible;
                }
            }
            catch (Exception ex)
            {
                LoadingText.Text = "Ошибка: " + DescribeError(ex);
                LoadingText.Visibility = Visibility.Visible;
            }
            finally
            {
                _isNavigating = false;
            }
        }

        private async void OnScrollUpClick(object sender, RoutedEventArgs e)
        {
            await ScrollPageAsync(-400);
        }

        private async void OnScrollDownClick(object sender, RoutedEventArgs e)
        {
            await ScrollPageAsync(400);
        }

        private async Task ScrollPageAsync(int deltaY)
        {
            if (_isNavigating || _currentTab == null || string.IsNullOrEmpty(_currentTab.Url))
            {
                return;
            }
            _isNavigating = true;
            try
            {
                LoadSettings();
                var result = await _api.ScrollAsync(_currentTab.Url, deltaY);
                if (result != null && result.Screenshot != null && result.Screenshot.Length > 0)
                {
                    await SetScreenshotAsync(result.Screenshot);
                    StatusText.Visibility = Visibility.Collapsed;
                }
            }
            catch (Exception ex)
            {
                StatusText.Text = "Ошибка: " + DescribeError(ex);
                StatusText.Visibility = Visibility.Visible;
            }
            finally
            {
                _isNavigating = false;
            }
        }

        private async void OnPageTapped(object sender, Windows.UI.Xaml.Input.TappedRoutedEventArgs e)
        {
            if (_isNavigating || _currentTab == null || string.IsNullOrEmpty(_currentTab.Url))
            {
                return;
            }
            var position = e.GetPosition(PageImage);
            var x = (int)(position.X / PageImage.ActualWidth * 390);
            var y = (int)(position.Y / PageImage.ActualHeight * 844);
            try
            {
                LoadSettings();
                var result = await _api.TapAsync(_currentTab.Url, x, y);
                if (result == null)
                {
                    return;
                }
                switch (result.Action)
                {
                    case "input":
                        _currentField = result.FieldName;
                        InputBox.Text = result.Value ?? string.Empty;
                        InputPanel.Visibility = Visibility.Visible;
                        InputBox.Focus(FocusState.Programmatic);
                        break;
                    case "navigate":
                        if (!string.IsNullOrEmpty(result.Url))
                        {
                            await NavigateAsync(result.Url);
                        }
                        break;
                    case "download":
                        if (!string.IsNullOrEmpty(result.DownloadUrl))
                        {
                            StatusText.Text = "Скачивание файла…";
                            StatusText.Visibility = Visibility.Visible;
                            var path = await _api.DownloadFileAsync(result.DownloadUrl);
                            StatusText.Text = "Сохранено: " + path;
                            StatusText.Visibility = Visibility.Visible;
                        }
                        break;
                    case "submit":
                        await RefreshAsync();
                        break;
                    default:
                        await RefreshAsync();
                        break;
                }
            }
            catch (Exception ex)
            {
                StatusText.Text = "Ошибка: " + DescribeError(ex);
                StatusText.Visibility = Visibility.Visible;
            }
        }

        private void OnInputCancel(object sender, RoutedEventArgs e)
        {
            InputPanel.Visibility = Visibility.Collapsed;
            InputBox.Text = string.Empty;
            _currentField = string.Empty;
        }

        private async void OnInputSubmit(object sender, RoutedEventArgs e)
        {
            var text = InputBox.Text;
            InputPanel.Visibility = Visibility.Collapsed;
            InputBox.Text = string.Empty;
            if (_currentTab == null || string.IsNullOrEmpty(_currentField))
            {
                return;
            }
            try
            {
                LoadSettings();
                var result = await _api.TypeTextAsync(_currentTab.Url, _currentField, text);
                if (result != null && result.Action == "submit")
                {
                    if (!string.IsNullOrEmpty(result.Url))
                    {
                        await NavigateAsync(result.Url);
                    }
                    else
                    {
                        await RefreshAsync();
                    }
                }
                else
                {
                    await RefreshAsync();
                }
            }
            catch (Exception ex)
            {
                StatusText.Text = "Ошибка: " + DescribeError(ex);
                StatusText.Visibility = Visibility.Visible;
            }
        }
    }
}
