using Windows.UI.Xaml;
using Windows.UI.Xaml.Controls;
using Lumaleum.Models;
using Lumaleum.Services;

namespace Lumaleum
{
    public sealed partial class TabsPage : Page
    {
        private TabManager _tabs;

        public TabsPage()
        {
            this.InitializeComponent();
            _tabs = TabManager.Current;
            TabsList.ItemsSource = _tabs.Tabs;
        }

        private void OnBackClick(object sender, RoutedEventArgs e)
        {
            Frame.GoBack();
        }

        private void OnTabClick(object sender, ItemClickEventArgs e)
        {
            var tab = e.ClickedItem as TabItem;
            if (tab != null)
            {
                _tabs.SetActive(tab);
                Frame.GoBack();
            }
        }

        private void OnCloseTabClick(object sender, RoutedEventArgs e)
        {
            var button = sender as Button;
            var tab = button?.Tag as TabItem;
            if (tab != null)
            {
                _tabs.CloseTab(tab);
            }
        }

        private void OnNewTabClick(object sender, RoutedEventArgs e)
        {
            _tabs.AddTab();
            Frame.GoBack();
        }
    }
}
