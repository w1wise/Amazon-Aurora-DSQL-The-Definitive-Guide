// Amazon Aurora DSQL: The Definitive Guide, by Wendy L. Wise
//
// HikariCP with the Aurora DSQL Connector for JDBC. The connector's jdbc:aws-dsql:
// URL prefix generates a fresh IAM token for every connection Hikari opens.
//
//   DSQL_ENDPOINT=<cluster-id>.dsql.us-east-1.on.aws DSQL_USER=admin mvn -q compile exec:java

import com.zaxxer.hikari.HikariConfig;
import com.zaxxer.hikari.HikariDataSource;
import com.zaxxer.hikari.HikariPoolMXBean;

import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;

public class PoolExample {

    public static void main(String[] args) throws Exception {
        String endpoint = System.getenv("DSQL_ENDPOINT");
        if (endpoint == null) {
            throw new IllegalStateException("Set DSQL_ENDPOINT to your cluster endpoint");
        }
        String user = System.getenv().getOrDefault("DSQL_USER", "app_role");

        HikariConfig config = new HikariConfig();
        config.setJdbcUrl("jdbc:aws-dsql:postgresql://" + endpoint + "/postgres?user=" + user);
        config.setMaximumPoolSize(20);
        config.setMinimumIdle(2);
        config.setMaxLifetime(55 * 60 * 1000L);  // milliseconds; keep below 60 minutes
        config.setIdleTimeout(10 * 60 * 1000L);

        try (HikariDataSource dataSource = new HikariDataSource(config)) {
            // 200 concurrent requests share at most 20 pooled connections.
            ExecutorService executor = Executors.newFixedThreadPool(50);
            List<Future<String>> results = new ArrayList<>();
            long start = System.nanoTime();
            for (int i = 0; i < 200; i++) {
                results.add(executor.submit(() -> randomItemName(dataSource)));
            }
            for (Future<String> result : results) {
                result.get();
            }
            long elapsedMs = (System.nanoTime() - start) / 1_000_000;
            executor.shutdown();

            HikariPoolMXBean pool = dataSource.getHikariPoolMXBean();
            System.out.printf("200 requests in %d ms using %d connections (max 20)%n",
                    elapsedMs, pool.getTotalConnections());
            System.out.println("Sample item: " + results.get(0).get());
        }
    }

    private static String randomItemName(HikariDataSource dataSource) throws SQLException {
        try (Connection conn = dataSource.getConnection();
             PreparedStatement stmt = conn.prepareStatement(
                     "SELECT name FROM myapp.items ORDER BY random() LIMIT 1");
             ResultSet rs = stmt.executeQuery()) {
            return rs.next() ? rs.getString(1) : null;
        }
    }
}
