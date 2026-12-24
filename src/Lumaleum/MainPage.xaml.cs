using System;
using Windows.UI.Xaml;
using Windows.UI.Xaml.Controls;
using Windows.UI.Xaml.Input;
using Windows.UI.Xaml.Navigation;
using Lumaleum.Models;
using Lumaleum.Services;

namespace Lumaleum
{
    public sealed partial class MainPage : Page
    {
        private TabManager _tabs;

        public MainPage()
        {
            this.InitializeComponent();
            _tabs = TabManager.Current;
            ContentFrame.Navigate(typeof(BrowserPage));
            Loaded += OnLoaded;
        }

        private void OnLoaded(object sender, RoutedEventArgs e)
        {
            UpdateAddressBar();
        }

        public void UpdateAddressBar()
        {
            var tab = _tabs.GetActiveTab();
            if (tab != null && !string.IsNullOrEmpty(tab.Url))
            {
                AddressBar.Text = tab.Url;
            }
        }

        private async void OnBackClick(object sender, RoutedEventArgs e)
        {
            if (ContentFrame.CanGoBack)
            {
                ContentFrame.GoBack();
            }
            else
            {
                var browserPage = ContentFrame.Content as BrowserPage;
                if (browserPage != null)
                {
                    await browserPage.GoBackAsync();
                }
            }
        }

        private async void OnForwardClick(object sender, RoutedEventArgs e)
        {
            var browserPage = ContentFrame.Content as BrowserPage;
            if (browserPage != null)
            {
                await browserPage.GoForwardAsync();
            }
        }

        private async void OnRefreshClick(object sender, RoutedEventArgs e)
        {
            var browserPage = ContentFrame.Content as BrowserPage;
            if (browserPage != null)
            {
                await browserPage.RefreshAsync();
            }
        }

        private async void OnAddressKeyDown(object sender, KeyRoutedEventArgs e)
        {
            if (e.Key == Windows.System.VirtualKey.Enter)
            {
                e.Handled = true;
                await NavigateFromAddressBarAsync();
            }
        }

        private async void OnAddressKeyUp(object sender, KeyRoutedEventArgs e)
        {
            if (e.Key == Windows.System.VirtualKey.Enter)
            {
                e.Handled = true;
                await NavigateFromAddressBarAsync();
            }
        }

        private async void OnGoClick(object sender, RoutedEventArgs e)
        {
            await NavigateFromAddressBarAsync();
        }

        private async System.Threading.Tasks.Task NavigateFromAddressBarAsync()
        {
            var browserPage = ContentFrame.Content as BrowserPage;
            if (browserPage != null)
            {
                await browserPage.NavigateAsync(AddressBar.Text.Trim());
            }
        }

        private void OnTabsClick(object sender, RoutedEventArgs e)
        {
            Frame.Navigate(typeof(TabsPage));
        }

        private void OnBookmarkClick(object sender, RoutedEventArgs e)
        {
            Frame.Navigate(typeof(BookmarksPage));
        }

        private void OnSettingsClick(object sender, RoutedEventArgs e)
        {
            Frame.Navigate(typeof(SettingsPage));
        }
    }
}
