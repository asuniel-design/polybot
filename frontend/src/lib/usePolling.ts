import useSWR from 'swr';

export function usePolling<T>(key: string | null, fetcher: () => Promise<T>, interval = 10000) {
  return useSWR<T>(key, fetcher, {
    refreshInterval: interval,
    revalidateOnFocus: false,
    dedupingInterval: 2000,
  });
}
