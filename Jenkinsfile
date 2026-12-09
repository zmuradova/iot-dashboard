pipeline {
    agent any
    triggers {
        // Detect new commits on GitHub. Replace with githubPush() if a webhook is configured.
        pollSCM('H/1 * * * *')
    }
    environment {
        IMAGE     = 'iot-dashboard'
        CONTAINER = 'iot-dashboard'
        HOST_PORT = '5050'
        MQTT_HOST = '192.168.232.253'
        // Jenkins on macOS has a minimal PATH; make docker/python3/curl findable
        PATH      = "/opt/homebrew/bin:/usr/local/bin:/Applications/Docker.app/Contents/Resources/bin:/usr/bin:/bin:${env.PATH}"
    }
    stages {
        stage('Checkout') {
            steps { checkout scm }   // retrieves the application from GitHub
        }
        stage('Validate syntax') {
            steps { sh 'python3 -m py_compile app.py sensor_store.py mqtt_service.py' }
        }
        stage('Unit tests') {
            steps {
                sh '''
                    python3 -m venv .venv
                    . .venv/bin/activate
                    pip install -q -r requirements-dev.txt
                    python -m pytest -v
                '''
            }
        }
        stage('Build image') {
            steps { sh 'docker build -t ${IMAGE}:${BUILD_NUMBER} -t ${IMAGE}:latest .' }
        }
        stage('Deploy') {
            steps {
                sh '''
                    docker rm -f ${CONTAINER} || true
                    docker run -d --name ${CONTAINER} --restart unless-stopped \
                        -p ${HOST_PORT}:5000 -e MQTT_HOST=${MQTT_HOST} ${IMAGE}:latest
                '''
            }
        }
        stage('Verify availability') {
            steps {
                sh '''
                    for i in $(seq 1 15); do
                        if curl -fsS http://localhost:${HOST_PORT}/health; then exit 0; fi
                        sleep 2
                    done
                    docker logs ${CONTAINER}
                    exit 1
                '''
            }
        }
    }
    post {
        failure { echo 'Pipeline failed - see stage logs above.' }
    }
}
