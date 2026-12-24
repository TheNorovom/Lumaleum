using System;
using System.Collections.ObjectModel;
using System.Linq;
using System.Threading.Tasks;
using Windows.Storage;
using Lumaleum.Models;

namespace Lumaleum.Services
{
    public sealed class TabManager
    {
        private const string FileName = "tabs.json";
        private static TabManager _current;

        public static TabManager Current
        {
            get
            {
                if (_current == null)
                {
                    _current = new TabManager();
                    _current.Load();
                }
                return _current;
            }
        }

        public ObservableCollection<TabItem> Tabs { get; } = new ObservableCollection<TabItem>();
        public TabItem ActiveTab { get; private set; }

        public TabManager()
        {
            if (Tabs.Count == 0)
            {
                var tab = new TabItem { IsActive = true };
                Tabs.Add(tab);
                ActiveTab = tab;
            }
            else
            {
                ActiveTab = Tabs.FirstOrDefault(t => t.IsActive) ?? Tabs[0];
            }
        }

        public TabItem GetActiveTab()
        {
            return ActiveTab;
        }

        public TabItem AddTab(string url = null, string title = null)
        {
            foreach (var t in Tabs)
            {
                t.IsActive = false;
            }
            var tab = new TabItem
            {
                Url = url ?? string.Empty,
                Title = title ?? "Новая вкладка",
                IsActive = true,
            };
            Tabs.Add(tab);
            ActiveTab = tab;
            return tab;
        }

        public void CloseTab(TabItem tab)
        {
            if (Tabs.Count <= 1)
            {
                tab.Url = string.Empty;
                tab.Title = "Новая вкладка";
                return;
            }
            var wasActive = tab.IsActive;
            Tabs.Remove(tab);
            if (wasActive)
            {
                var next = Tabs.FirstOrDefault();
                if (next != null)
                {
                    next.IsActive = true;
                    ActiveTab = next;
                }
            }
        }

        public void SetActive(TabItem tab)
        {
            foreach (var t in Tabs)
            {
                t.IsActive = false;
            }
            tab.IsActive = true;
            ActiveTab = tab;
        }

        public void Save()
        {
            SaveAsync().DoNotWait();
        }

        private async Task SaveAsync()
        {
            try
            {
                var folder = ApplicationData.Current.LocalFolder;
                var file = await folder.CreateFileAsync(FileName, CreationCollisionOption.ReplaceExisting);
                var arr = new Windows.Data.Json.JsonArray();
                foreach (var tab in Tabs)
                {
                    var obj = new Windows.Data.Json.JsonObject();
                    obj.SetNamedValue("id", Windows.Data.Json.JsonValue.CreateStringValue(tab.Id));
                    obj.SetNamedValue("title", Windows.Data.Json.JsonValue.CreateStringValue(tab.Title));
                    obj.SetNamedValue("url", Windows.Data.Json.JsonValue.CreateStringValue(tab.Url));
                    obj.SetNamedValue("active", Windows.Data.Json.JsonValue.CreateBooleanValue(tab.IsActive));
                    arr.Add(obj);
                }
                await FileIO.WriteTextAsync(file, arr.Stringify());
            }
            catch
            {
            }
        }

        private void Load()
        {
            LoadAsync().DoNotWait();
        }

        private async Task LoadAsync()
        {
            try
            {
                var folder = ApplicationData.Current.LocalFolder;
                var file = await folder.GetFileAsync(FileName);
                var json = await FileIO.ReadTextAsync(file);
                Tabs.Clear();
                var arr = Windows.Data.Json.JsonArray.Parse(json);
                foreach (var value in arr)
                {
                    var obj = value.GetObject();
                    var tab = new TabItem
                    {
                        Id = obj.GetNamedValue("id").GetString(),
                        Title = obj.GetNamedValue("title").GetString(),
                        Url = obj.GetNamedValue("url").GetString(),
                        IsActive = obj.GetNamedValue("active").GetBoolean(),
                    };
                    Tabs.Add(tab);
                }
                if (Tabs.Count > 0)
                {
                    ActiveTab = Tabs.FirstOrDefault(t => t.IsActive) ?? Tabs[0];
                }
            }
            catch
            {
            }
        }
    }
}
